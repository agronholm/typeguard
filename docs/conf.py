from importlib.metadata import version as get_version

from packaging.version import parse

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.intersphinx",
    "sphinx_autodoc_typehints",
    "rst.linker",
]

templates_path = ["_templates"]
source_suffix = ".rst"
master_doc = "index"
project = "Typeguard"
author = "Alex Grönholm"
copyright = "2015, " + author

v = parse(get_version("typeguard"))
version = v.base_version
release = v.public

language = "en"

exclude_patterns = ["_build"]
pygments_style = "sphinx"
autodoc_default_options = {"members": True}
autodoc_type_aliases = {
    "TypeCheckerCallable": "typeguard.TypeCheckerCallable",
    "TypeCheckFailCallback": "typeguard.TypeCheckFailCallback",
    "TypeCheckLookupCallback": "typeguard.TypeCheckLookupCallback",
}
todo_include_todos = False

html_theme = "sphinx_rtd_theme"
htmlhelp_basename = "typeguarddoc"

intersphinx_mapping = {
    # Keep references to removed APIs and pre-3.14 typing object kinds resolvable.
    "legacy-python": ("https://docs.python.org/3.13/", None),
    "python": ("https://docs.python.org/3/", None),
}

# Link issue references, PEPs and release dates in the changelog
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
