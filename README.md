# software-factory

A starter web app with a TypeScript frontend and Python API.

## Run locally

Start the backend from the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn main:app --reload --app-dir backend
```

In another terminal, start the frontend:

```sh
npm --prefix frontend install
npm --prefix frontend run dev
```

Open the URL printed by Vite. The frontend calls the backend's `/api/health`
endpoint through the development proxy.

## Test and build

```sh
python -m unittest discover -s backend
npm --prefix frontend run build
```
