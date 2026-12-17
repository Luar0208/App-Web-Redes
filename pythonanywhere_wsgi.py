# Plantilla del archivo WSGI de PythonAnywhere.
# Copiar su contenido en el editor de la pestaña Web (sustituir USUARIO).
import sys

project_home = "/home/USUARIO/proyecto"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

from __init__ import app as application
