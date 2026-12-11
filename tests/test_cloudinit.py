

def test_rendered_configs_pass_cloud_init_schema(tmp_path):
    """cloud-init's own schema check (skipped where cloud-init is not installed)."""
    import shutil, subprocess
    import pytest
    if not shutil.which("cloud-init"):
        pytest.skip("cloud-init not installed")
    from shipops import cloudinit
    docs = {"vm": cloudinit.render(cloudinit.VmUserData(name="gt8", ssh_public_keys=["ssh-ed25519 AAAA x"], git_name="n",
                                                         git_email="e@example.invalid", gate_host="gate", gate_user="u")),
            "builder": cloudinit.render_builder(["ssh-ed25519 AAAA x"], packages=["curl"], runcmd=["true"])}
    for name, doc in docs.items():
        f = tmp_path / f"{name}.yaml"; f.write_text(doc)
        r = subprocess.run(["cloud-init", "schema", "-c", str(f)], capture_output=True, text=True)
        assert "Valid schema" in (r.stdout + r.stderr), f"{name}: {(r.stdout + r.stderr)[-400:]}"
