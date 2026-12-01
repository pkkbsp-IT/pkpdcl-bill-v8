from pythonforandroid.recipe import PythonRecipe


class ReportlabRecipe(PythonRecipe):
    version = "4.2.5"
    url = "https://files.pythonhosted.org/packages/source/r/reportlab/reportlab-{version}.tar.gz"
    depends = ["python3", "pillow", "setuptools"]
    call_hostpython_via_targetpython = False
    install_in_hostpython = False


recipe = ReportlabRecipe()
