# caniollama landing page

Static page: `index.html` + `config.js`. No build step.

## Deploy

Set the publish/output directory to `landing` and leave the build command empty.

- **Vercel:** New Project → import repo → Root Directory `landing`, Framework "Other", no build command.
- **Netlify:** Base directory `landing`, publish directory `landing` (or `.` relative to base), build command empty.
- **Cloudflare Pages:** Build command empty, build output directory `landing`.

Then add a custom domain (e.g. `caniollama.ghimireanjal.com.np`) as a CNAME to the host's target.

## Live registry lookup

The "Query the registry" panel looks models up in the registry set in `config.js`, which is the public one by default.
If that registry can't be reached, the page shows the self-host steps instead.

To use a local registry, run `uv run uvicorn compat_registry.main:app` in `compat-registry/`, set `registryUrl`
to `http://localhost:8000` and open the page as described below.

## Preview locally

```bash
python3 -m http.server -d landing 5500   # http://localhost:5500
```
