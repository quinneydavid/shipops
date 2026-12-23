#!/usr/bin/env bash
# ShipOps TV GPU check: runs the image once as a throwaway pod on the GPU node, in a temporary namespace that is
# deleted afterwards, and reports Chromium's GPU renderer string (must not be SwiftShader), fps, and whether an HLS
# segment was produced. The pod renders the image's built-in demo War Room; it needs no access to your lab.
#
#   deploy/tv/gpucheck.sh --kubeconfig ~/.kube/config --image registry.example.com/shipops/shipops-tv:0.1.0 \
#       [--node gpu-node-name] [--runtime-class nvidia] [--seconds 20] [--profile standard|native|relay] [--gl auto|vulkan|gl-egl] \
#       [--capture auto|tab|screencast] \
#       [--pull-secret-from namespace/secret] [--timeout 900] [--keep]
#
# Exit code 0 = PASS (GPU renderer + at least one segment), 1 = FAIL, 2 = could not run the check.
# Needs kubectl (and python3 for the summary). Creates: one namespace (Pod Security restricted), optionally one
# copied image pull secret, one pod. Deletes the namespace on exit unless --keep.
set -euo pipefail

KUBECONFIG_ARG="" IMAGE="" NODE="" RUNTIME_CLASS="nvidia" SECONDS_RUN=20 PROFILE=standard GL="auto" CAPTURE="auto" PULL_FROM="" TIMEOUT=900 KEEP=0
usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --kubeconfig) KUBECONFIG_ARG="$2"; shift 2 ;;
    --image) IMAGE="$2"; shift 2 ;;
    --node) NODE="$2"; shift 2 ;;
    --runtime-class) RUNTIME_CLASS="$2"; shift 2 ;;
    --seconds) SECONDS_RUN="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --gl) GL="$2"; shift 2 ;;
    --capture) CAPTURE="$2"; shift 2 ;;
    --pull-secret-from) PULL_FROM="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --keep) KEEP=1; shift ;;
    -h|--help) usage ;;
    *) echo "unknown argument: $1" >&2; usage ;;
  esac
done
[[ -n "$KUBECONFIG_ARG" && -n "$IMAGE" ]] || usage
[[ -f "$KUBECONFIG_ARG" ]] || { echo "kubeconfig not found: $KUBECONFIG_ARG" >&2; exit 2; }
[[ "$SECONDS_RUN" =~ ^[0-9]+$ && "$TIMEOUT" =~ ^[0-9]+$ ]] || { echo "--seconds/--timeout must be numbers" >&2; exit 2; }
[[ "$PROFILE" =~ ^(standard|native|relay)$ ]] || { echo "unknown TV profile" >&2; exit 2; }
[[ "$GL" =~ ^(auto|vulkan|gl-egl)$ ]] || { echo "--gl must be auto, vulkan or gl-egl" >&2; exit 2; }
[[ "$CAPTURE" =~ ^(auto|tab|screencast)$ ]] || { echo "--capture must be auto, tab or screencast" >&2; exit 2; }
command -v kubectl >/dev/null || { echo "kubectl not found" >&2; exit 2; }

k() { kubectl --kubeconfig "$KUBECONFIG_ARG" "$@"; }
NS="shipops-tv-gpucheck-$(date +%s)-$RANDOM"
POD="gpucheck"

cleanup() {
  local rc=$?
  if [[ "$KEEP" == 1 ]]; then
    echo "kept namespace $NS (delete with: kubectl --kubeconfig $KUBECONFIG_ARG delete namespace $NS)"
  else
    echo "cleaning up: deleting namespace $NS"
    k delete namespace "$NS" --wait=true --timeout=180s >/dev/null 2>&1 || echo "warning: namespace $NS not deleted yet" >&2
  fi
  exit "$rc"
}

echo "cluster:  $(k config current-context 2>/dev/null || echo '?')"
k version --request-timeout=15s >/dev/null 2>&1 || { echo "cannot reach the cluster with $KUBECONFIG_ARG" >&2; exit 2; }
k get runtimeclass "$RUNTIME_CLASS" >/dev/null 2>&1 || { echo "runtimeClass $RUNTIME_CLASS not found" >&2; exit 2; }
if [[ -n "$NODE" ]]; then
  k get node "$NODE" >/dev/null 2>&1 || { echo "node $NODE not found" >&2; exit 2; }
  echo "node:     $NODE ($(k get node "$NODE" -o jsonpath='{.status.allocatable.nvidia\.com/gpu}' 2>/dev/null || echo '?') GPU slots allocatable)"
fi
echo "image:    $IMAGE"
echo "namespace $NS (temporary)"

trap cleanup EXIT INT TERM
k create namespace "$NS" >/dev/null
k label namespace "$NS" pod-security.kubernetes.io/enforce=restricted app.kubernetes.io/part-of=shipops-tv-gpucheck >/dev/null

PULL_SPEC=""
if [[ -n "$PULL_FROM" ]]; then
  SRC_NS="${PULL_FROM%%/*}" SRC_NAME="${PULL_FROM#*/}"
  # copy only type + data (no ownerReferences/uid), never printed
  k get secret -n "$SRC_NS" "$SRC_NAME" -o json \
    | python3 -c 'import json,sys; s=json.load(sys.stdin); print(json.dumps({"apiVersion":"v1","kind":"Secret","type":s["type"],"metadata":{"name":"pull"},"data":s["data"]}))' \
    | k apply -n "$NS" -f - >/dev/null
  PULL_SPEC='  imagePullSecrets: [{name: pull}]'
fi
NODE_SPEC=""
[[ -n "$NODE" ]] && NODE_SPEC="  nodeSelector: {kubernetes.io/hostname: \"$NODE\"}"

k apply -n "$NS" -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: $POD
  labels: {app.kubernetes.io/name: shipops-tv-gpucheck}
spec:
  restartPolicy: Never
  activeDeadlineSeconds: $((TIMEOUT + 120))
  runtimeClassName: $RUNTIME_CLASS
  automountServiceAccountToken: false
  enableServiceLinks: false
$NODE_SPEC
$PULL_SPEC
  tolerations:
    - {key: nvidia.com/gpu, operator: Exists, effect: NoSchedule}
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: check
      image: "$IMAGE"
      args: ["check", "--profile", "$PROFILE", "--seconds", "$SECONDS_RUN", "--gl", "$GL", "--capture", "$CAPTURE"]
      env:
        - {name: NVIDIA_DRIVER_CAPABILITIES, value: all}
      resources:
        requests: {cpu: 500m, memory: 1Gi}
        limits: {cpu: "4", memory: 3Gi, nvidia.com/gpu: 1}
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities: {drop: [ALL]}
      volumeMounts:
        - {name: tmp, mountPath: /tmp}
        - {name: shm, mountPath: /dev/shm}
  volumes:
    - {name: tmp, emptyDir: {sizeLimit: 2Gi}}
    - {name: shm, emptyDir: {medium: Memory, sizeLimit: 1Gi}}
EOF

echo "waiting for the pod (image pull can take a while the first time; timeout ${TIMEOUT}s)..."
deadline=$(( $(date +%s) + TIMEOUT )) phase="" last=""
while :; do
  phase=$(k get pod -n "$NS" "$POD" -o jsonpath='{.status.phase}' 2>/dev/null || true)
  why=$(k get pod -n "$NS" "$POD" -o jsonpath='{.status.containerStatuses[0].state.waiting.reason}{.status.conditions[?(@.type=="PodScheduled")].reason}' 2>/dev/null || true)
  [[ "$phase/$why" != "$last" ]] && { echo "  $phase ${why}"; last="$phase/$why"; }
  [[ "$phase" == "Succeeded" || "$phase" == "Failed" ]] && break
  if [[ "$why" =~ ErrImagePull|ImagePullBackOff|InvalidImageName|CreateContainerConfigError ]]; then
    echo "pod cannot start: $why" >&2; k describe pod -n "$NS" "$POD" | tail -n 15 >&2; exit 2
  fi
  if (( $(date +%s) > deadline )); then
    echo "timed out waiting for the pod" >&2; k describe pod -n "$NS" "$POD" | tail -n 25 >&2; exit 2
  fi
  sleep 5
done

echo "node:     $(k get pod -n "$NS" "$POD" -o jsonpath='{.spec.nodeName}')"
echo "---- pod output ----"
LOGS=$(k logs -n "$NS" "$POD" 2>&1 || true)
printf '%s\n' "$LOGS" | grep -v '^SHIPOPS_TV_CHECK ' || true
echo "--------------------"
REPORT=$(printf '%s\n' "$LOGS" | sed -n 's/^SHIPOPS_TV_CHECK //p' | tail -n 1)
if [[ -z "$REPORT" ]]; then
  echo "no report line from the pod (phase $phase)" >&2
  exit 2
fi
printf '%s' "$REPORT" | python3 -c '
import json, sys
r = json.load(sys.stdin)
print("renderer   %s  %s" % (r.get("renderer"), "(GPU)" if r.get("gpu") else "(SOFTWARE)"))
print("gl mode    %s" % r.get("gl"))
print("fps        page %s while encoding (%s idle), capture %s" % (r.get("page_fps"), r.get("page_fps_idle"), r.get("capture_fps")))
print("pictures   by %s %s" % (r.get("capture"), r.get("capture_reason") or ""))
print("video      %s new pictures/s, %s%% repeats" % (r.get("fresh_fps"), r.get("repeat_pct")))
print("canvas     %s x %s, peak triangles %s" % (r.get("canvas_width"), r.get("canvas_height"), r.get("peak_triangles")))
print("encoder    %s, %s" % (r.get("encoder"), r.get("ffmpeg")))
print("segments   %s written, first %s bytes" % (r.get("segments"), r.get("segment_bytes")))
print("result     %s" % ("PASS" if r.get("ok") else "FAIL"))
for p in r.get("problems", []): print("  - " + p)
sys.exit(0 if r.get("ok") else 1)
'
