from __future__ import annotations

extensions = [
    "sphinx.ext.autodoc",
    "jaraco.packaging.sphinx",
]

master_doc = "index"
html_theme = "furo"

# Link dates and other references in the changelog
extensions += ["rst.linker"]
link_files = {
    "../NEWS.rst": {
        "replace": [
            {
                "pattern": r"(Issue #|\B#)(?P<issue>\d+)",
                "url": "https://github.com/agronholm/typeguard/issues/{issue}",
            },
            {
                "pattern": r"(?m:^((?P<scm_version>v?\d+(\.\d+){1,2}))\n[-=]+\n)",
                "with_scm": "{text}\n{rev[timestamp]:%Y-%m-%d}\n",
            },
            {
                "pattern": r"PEP[- ](?P<pep_number>\d+)",
                "url": "https://peps.python.org/pep-{pep_number:0>4}/",
            },
        ],
    }
}

# Be strict about any broken references
nitpicky = True
nitpick_ignore: list[tuple[str, str]] = []

# Include Python intersphinx mapping to prevent failures
# jaraco/skeleton#51
extensions += ["sphinx.ext.intersphinx"]
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
}

# Preserve authored syntax for defaults
autodoc_preserve_defaults = True

# Add support for linking usernames, PyPI projects, Wikipedia pages
github_url = "https://github.com/"
extlinks = {
    "user": (f"{github_url}%s", "@%s"),
    "pypi": ("https://pypi.org/project/%s", "%s"),
    "wiki": ("https://wikipedia.org/wiki/%s", "%s"),
}
extensions += ["sphinx.ext.extlinks"]

# local
# Retain Typeguard's type hint support and links to removed Python APIs.
extensions += ["sphinx_autodoc_typehints"]
intersphinx_mapping["legacy-python"] = ("https://docs.python.org/3.13/", None)
autodoc_default_options = {"members": True}
autodoc_type_aliases = {
    "TypeCheckerCallable": "typeguard.TypeCheckerCallable",
    "TypeCheckFailCallback": "typeguard.TypeCheckFailCallback",
    "TypeCheckLookupCallback": "typeguard.TypeCheckLookupCallback",
}

htmlhelp_basename = "typeguarddoc"


def set_project_metadata(app, config):
    # The published metadata uses "Source code" instead of "Source".
    config.source_url = config.source_url or "https://github.com/agronholm/typeguard"
    config.package_url = config.package_url or config.source_url
    # Some metadata writers omit the author when no email is given.
    config.author = config.author or "Alex Grönholm"
    config.copyright = f"2015, {config.author}"


def setup(app):
    app.connect("config-inited", set_project_metadata, priority=600)
