from shipops import nutanix


def test_guest_shutdown_sends_json_body(monkeypatch):
    client = nutanix.PrismClient("https://prism.example:9440", "u", "p", verify_tls=False, vmm_version="v4.2")
    sent = []
    monkeypatch.setattr(client, "get_vm", lambda ext_id: ({}, "etag-1"))
    monkeypatch.setattr(client, "wait_task", lambda body: {})
    monkeypatch.setattr(client, "request", lambda method, path, body=None, etag=None: sent.append((path, body)) or ({}, {}))
    client.power("vm-1", "guest-shutdown")
    client.power("vm-1", "power-on")
    assert sent[0] == ("/api/vmm/v4.2/ahv/config/vms/vm-1/$actions/guest-shutdown", {})
    assert sent[1][1] is None
