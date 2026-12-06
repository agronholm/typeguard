News fragments
==============

Each user-facing change gets a news fragment in this directory instead of an edit to
``NEWS.rst``. At release time, the fragments are compiled into ``NEWS.rst`` by
towncrier_ (via ``tox -e finalize``) and deleted.

Name the file ``<number>.<type>.rst``, where ``<number>`` is the number of the issue the
change fixes (or of the pull request, if there is no issue), and ``<type>`` is one of:

* ``feature``: a new feature (triggers a minor release)
* ``bugfix``: a bug fix
* ``doc``: a documentation improvement
* ``removal``: a deprecation or removal of a public API, or another backwards
  incompatible change (triggers a major release)
* ``misc``: anything else worth mentioning

For example, ``newsfragments/999.bugfix.rst`` might contain::

    Fixed big bad boo-boo in the pytest plugin.

Write the entry as a complete sentence in the past tense, describing the change from the
user's point of view. The issue number is added automatically, so don't include it in
the text. If a change has no number to refer to, start the name with ``+`` (for example,
``+drop-python-3.9.removal.rst``).

.. _towncrier: https://towncrier.readthedocs.io/
