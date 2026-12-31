from veiled import __version__

project = "veiled.py"
copyright = "2026, Veiled"
release = __version__
extensions = ["myst_parser", "sphinx.ext.autodoc"]
exclude_patterns = ["_build", "migration.md"]
suppress_warnings = ["ref.python"]
html_theme = "furo"
html_title = f"veiled.py {release}"
add_module_names = False
autodoc_member_order = "bysource"
autodoc_typehints = "signature"
autodoc_default_options = {
    "members": True,
    "imported-members": True,
    "inherited-members": "BaseException, Enum, int, str, tuple, dict, list, Generic",
    "exclude-members": "Any",
}
