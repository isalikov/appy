import { createApiClient } from '@appy/api-client'
import { appUrl } from '@appy/config'

// The API shares the origin with this SPA through the gateway (`/api`), so the session cookies
// travel with every request and no CORS is involved.
export const api = createApiClient(appUrl('api'))
