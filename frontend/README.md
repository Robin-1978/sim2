# Sim2 Web V2

Use Node 22.12 or newer in the checkout.

```sh
npm ci --prefix frontend
npm run build --prefix frontend
sim2 serve --host 127.0.0.1 --port 8080
```

Open [the player preview](http://127.0.0.1:8080/v2/) or
[the workbench preview](http://127.0.0.1:8080/v2/admin.html). The workbench uses
the Operator credential printed by the local server. For an existing owner link
you can keep the fragment and replace its path with /v2/.

`npm run build` type-checks the source and writes the two HTML entry points and
hashed assets to the ignored directory src/sim2/web/v2. The release builder runs
this step before packaging the wheel. Users installing that wheel can use
`sim2 serve` directly.

```sh
python -m pytest -q tests/test_web_v2.py
```

The browser suite uses Chromium, temporary instances and the real HTTP API with
an offline provider factory. Build first so pytest can discover the static
preview files.
