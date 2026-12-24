# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import os
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

# Add the parent directory to sys.path so Sphinx can find the OpenSTRAN module
sys.path.insert(0, os.path.abspath('../../src'))

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = 'OpenSTRAN'
copyright = '2023, Xavier Montoya, PE'
author = 'Xavier Montoya, PE'
# The metadata function is imported under another name because Sphinx reads
# any name called `version` in this file as its own `version` setting.
try:
    release = package_version('OpenSTRAN')
except PackageNotFoundError:
    release = '0.0.0+unknown'
# Sphinx's short version is the major.minor part of the release.
version = '.'.join(release.split('.')[:2])

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.autosummary',
    'sphinx.ext.doctest',
    'sphinx.ext.intersphinx',
    'sphinx.ext.viewcode',
    'sphinx.ext.napoleon'
]

templates_path = ['_templates']
exclude_patterns = []

# Every cross-reference must resolve; CI and Read the Docs fail on warnings.
nitpicky = True

# ignore unknown type hints
nitpick_ignore = [('py:class', 'optional')]

# Type hints go in the parameter descriptions: the dataclass signatures are
# long, and Sphinx cannot cross-reference parts of some annotations there.
autodoc_typehints = 'description'
autodoc_typehints_description_target = 'documented'

intersphinx_mapping = {
    'python': ('https://docs.python.org/3', None),
    'numpy': ('https://numpy.org/doc/stable', None),
    'scipy': ('https://docs.scipy.org/doc/scipy', None),
}


# -- Doctest -----------------------------------------------------------------
# The examples on every page and in the docstrings run with ``make doctest``,
# with warnings as errors.

doctest_global_setup = '''
import warnings
warnings.simplefilter("error")
from OpenSTRAN import Model, Shape, SnapWarning
'''


# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = 'sphinx_rtd_theme'


# The docstrings write NumPy's array type as np.ndarray or ndarray.
def _numpy_array(app, env, node, contnode):
    if node.get('reftarget') in ('np.ndarray', 'ndarray'):
        from sphinx.ext.intersphinx import missing_reference
        node['reftarget'] = 'numpy.ndarray'
        return missing_reference(app, env, node, contnode)
    return None


def setup(app):
    app.connect('missing-reference', _numpy_array, priority=400)
