# ActiveSeed ChatFAQ legacy SvelteKit front

This fork-only front remains available for local compatibility checks. It is
**not** the Admin service deployed by `snow.yml`: that service now lives in
`admin/` and consumes the canonical Svelte widget package built from
`widget/src/`. The preserved `front/src/lib/widget/` mirrors the canonical
widget implementation, except for its relative audio and locale imports.
Keep both copies in sync when changing the widget; the deployed package is
built only from `widget/src/`.

## Local checks

From the repository root, install the front's dependencies, then build the
package and application. The front pins pnpm 10.29.2 (`corepack pnpm` or
`npx pnpm@10.29.2`):

```sh
cd front
pnpm install --frozen-lockfile --ignore-scripts
pnpm --dir ../widget run package
pnpm run test
pnpm run check
pnpm run build
```

The front links `../widget`, but its legacy build still compiles its mirrored
`front/src/lib/widget/` into a separate UMD bundle copied to
`/widget/chatfaq-widget.umd.js`. That output is **not** the deployed Admin's
embed. Build the deployed widget from `widget/` and the Admin from `admin/`;
external hosts must supply browser-reachable HTTP and WebSocket backend
origins.

## Runtime

For this legacy front, `API_URL` is the server-side Django origin (default
`http://127.0.0.1:8000`).
The browser uses same-origin HTTP `/back` requests, proxied by the Node hook
or an ingress. `/demo?widget_id=<id>` mounts the mirrored widget.
For local Docker testing, `API_URL` must be reachable
**from the container**: the default `127.0.0.1:8000` only works with host
networking, not a bridged container. A WS 101 alone does not establish that
the HTTP configuration request succeeded.

`PUBLIC_CHATFAQ_WS` is the browser-reachable WebSocket origin, for example
`wss://backend.example.org` (no `/back/ws` suffix). Set it when serving
`adapter-node` directly: the Node hook proxies HTTP, **not WebSocket upgrades**.
If an ingress already routes `/back/ws` to Django, the default same-origin
WebSocket URL works. The development Vite proxy handles WebSocket upgrades.

Do not point an HTTPS page at a `ws://` origin; use `wss://`.
