from flask import Flask, request, render_template

app = Flask(__name__)

@app.get("/")
def index():
    return render_template("index.html")

@app.route("/procesar", methods=["GET", "POST"])
def procesar():
    if request.method == "GET":
        nombre = request.args.get("nombre", "Sin nombre (GET)")
        metodo = "GET"

    else:  # POST
        nombre = request.form.get("nombre", "Sin nombre (POST)")
        metodo = "POST"

    return render_template("procesar.html", nombre=nombre, metodo=metodo)

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0")