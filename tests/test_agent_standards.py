"""agent.standards: extra agent guide standards on every project VM (vmtools.standards, context.files_for)."""
from shipops import context, settings_edit, vmtools


class S:
    def __init__(self, raw):
        self.raw = raw

    def get(self, path, default=None):
        node = self.raw
        for k in path.split("."):
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node


STD = {"agent": {"standards": [{"name": "product-language", "text": "# Product language\n<PRODUCT> is enterprise software."}]}}


def guide_of(settings, spec=None):
    files = context.files_for({"name": "gt8", "repo": "org/gt8"}, settings, True, spec)
    return next(c for path, _, c, _ in files if path.endswith("CLAUDE.md"))


def test_standard_renders_into_the_guide_and_changes_the_version():
    with_std, without = guide_of(S(STD)), guide_of(S({}))
    assert with_std.startswith(without) and "# Product language" in with_std
    v = lambda st: context.version(context.files_for({"name": "gt8"}, st, True), {})
    assert v(S(STD)) != v(S({}))


def test_placeholder_is_the_product_name_else_the_project_name():
    assert "Gt8 Console is enterprise software." in guide_of(S(STD), {"name": "gt8", "product_name": "Gt8 Console"})
    assert "gt8 is enterprise software." in guide_of(S(STD))
    assert vmtools.PRODUCT not in guide_of(S(STD))


def test_project_opts_out():
    assert "# Product language" not in guide_of(S(STD), {"name": "gt8", "agent_standards": False})


def test_settings_form_needs_name_and_text():
    f = next(x for x in settings_edit.SCHEMA["agent"]["fields"] if x["path"] == "agent.standards")
    assert f["check"] == "standards" and f["shape"] == "list"
