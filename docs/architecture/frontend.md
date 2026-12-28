# Frontend

`frontend/src/App.tsx` connects routes to pages, layouts and protected views.
Check `ProtectedRoute.tsx` for navigation behavior. The backend enforces access
to the data independently.

`frontend/src/api.tsx` builds the request URL from `API`, `API_VERSION` and the
endpoint, sends credentials with Axios, and converts failures into `ApiError`.
The production client uses the page origin and the `/api/v1` prefix by
default. Caddy forwards API requests. The error parser handles text,
nested messages and validation error arrays.

The dashboard requests the fleet view for more than five devices. When
working with [historical intervals](backend.md#metric-history), preserve
the sample count and range in tooltips. The anomaly inspector requests
original readings with `raw_only=true`. Gaps around an older opening can
be expected after rotation.

When changing a response, follow the field from the corresponding Python
schema to the page and its child components. Check loading, empty, failed and
successful responses. Verify that 401 and 403 responses are handled correctly
with an expired session and a non-admin account.

From the repository root, run `npm ci --prefix frontend` when setting up,
then `npm run lint --prefix frontend` and `npm run build --prefix frontend`.
Exercise the affected route in the browser after changing interactions.
