Contributing to Typeguard
=========================

.. highlight:: bash

If you wish to contribute a fix or feature to Typeguard, please follow the following
guidelines.

When you make a pull request against the main Typeguard codebase, Github runs the test
suite against your modified code. Before making a pull request, you should ensure that
the modified code passes tests and code quality checks locally.

Running the test suite
----------------------

Tool configuration lives in ``pytest.ini``, ``mypy.ini``, ``ruff.toml``,
``.coveragerc`` and ``tox.ini``. Project-specific settings are marked with
``# local`` comments. Packaging metadata and development dependency groups remain
in ``pyproject.toml``.

You can run the test suite two ways: either with tox_, or by running pytest_ directly.

To run tox_ against all supported (of those present on your system) Python versions::

    tox

Tox will handle the installation of dependencies in separate virtual environments.

To pass arguments to the underlying pytest_ command, you can add them after ``--``, like
this::

    tox -- -k somekeyword

To use pytest directly, you can set up a virtual environment and install the project in
development mode along with its test dependencies (virtualenv activation demonstrated
for Linux and macOS; on Windows you need ``venv\Scripts\activate`` instead)::

    python -m venv venv
    source venv/bin/activate
    python -m pip install "tox >= 4.22"
    tox -e py312

Use the environment for your Python version. Plain ``tox`` runs all available
interpreters. The default environments run the tests, validate the README,
check formatting and lint with Ruff, check types with mypy on CPython, and
measure coverage. To run pytest_ directly with the same plugins, use pip 25.1
or later::

    python -m pip install -e . --group test --group check --group type --group cover --group enabler
    python -m pytest

Keep ``origin/main`` up to date and run ``tox -e diffcov`` to require coverage
on changed source lines. The report is written to ``diffcov.html``.

Building the documentation
--------------------------

To build the documentation, run ``tox -e docs``. This will place the documentation in
``build/sphinx/html`` where you can open ``index.html`` to view the formatted
documentation.

Typeguard uses ReadTheDocs_ to automatically build the documentation so the above
procedure is only necessary if you are modifying the documentation and wish to check the
results before committing.

Typeguard uses pre-commit_ to perform several code style/quality checks. It is
recommended to activate pre-commit_ on your local clone of the repository (using
``pre-commit install``) to ensure that your changes will pass the same checks on GitHub.

Adding a changelog entry
------------------------

User-facing changes, like bug fixes and new features, need an entry in the changelog.
Rather than editing ``NEWS.rst`` directly, add a news fragment to the ``newsfragments``
directory, named ``<number>.<type>.rst``, where ``<number>`` is the number of the issue
your change fixes (or of your pull request, if there is no issue) and ``<type>`` is one
of ``feature``, ``bugfix``, ``doc``, ``removal`` or ``misc``. For example, a fix for
issue #999 would go in ``newsfragments/999.bugfix.rst``::

    Fixed big bad boo-boo in the pytest plugin.

The fragments are compiled into the changelog by towncrier_ when a release is made. See
``newsfragments/README.rst`` for the details.

Making a pull request on Github
-------------------------------

To get your changes merged to the main codebase, you need a Github account.

#. Fork the repository (if you don't have your own fork of it yet) by navigating to the
   `main Typeguard repository`_ and clicking on "Fork" near the top right corner.
#. Clone the forked repository to your local machine with
   ``git clone git@github.com:yourusername/typeguard``.
#. Create a branch for your pull request, like ``git checkout -b myfixname``
#. Make the desired changes to the code base.
#. Commit your changes locally. If your changes close an existing issue, add the text
   ``Fixes #XXX.`` or ``Closes #XXX.`` to the commit message (where XXX is the issue
   number).
#. Push the changeset(s) to your forked repository (``git push``)
#. Navigate to Pull requests page on the original repository (not your fork) and click
   "New pull request"
#. Click on the text "compare across forks".
#. Select your own fork as the head repository and then select the correct branch name.
#. Click on "Create pull request".

If you have trouble, consult the `pull request making guide`_ on opensource.com.

.. _Docker: https://docs.docker.com/desktop/#download-and-install
.. _docker compose: https://docs.docker.com/compose/
.. _towncrier: https://towncrier.readthedocs.io/
.. _tox: https://tox.readthedocs.io/en/latest/install.html
.. _pre-commit: https://pre-commit.com/#installation
.. _pytest: https://pypi.org/project/pytest/
.. _ReadTheDocs: https://readthedocs.org/
.. _main Typeguard repository: https://github.com/agronholm/typeguard
.. _pull request making guide: https://opensource.com/article/19/7/create-pull-request-github
