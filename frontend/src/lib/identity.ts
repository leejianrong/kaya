/**
 * Kaya's own cookie-session identity (ADR 0012, KAN-1739) — GitHub login, logout, and PAT
 * self-service. **Deliberately separate from `lib/api.ts`/`lib/auth.ts`.**
 *
 * `lib/auth.ts`'s whole argument is "one module owns the bearer", and that module's bearer is a
 * pasted `kaya_pat_…` (or, until KAN-1740, a pandan PAT) sent as an `Authorization` header. This
 * module authenticates a **different** way — a same-origin, httpOnly session cookie kaya's own
 * backend sets on GitHub login (`app/identity/`) — and exists specifically so a caller can mint
 * their *first* PAT without already holding one. Reusing `apiRequest` here would be wrong twice
 * over: it throws before the request when no bearer is set (exactly the state a first-time visitor
 * is in), and it would attach a bearer this seam has no business sending.
 *
 * No credential ever passes through this module's own code — the cookie is attached by the browser
 * automatically (`credentials: 'same-origin'`, harmless here since the SPA and the API already
 * share an origin, ADR 0010) and read only by the backend. There is nothing here for
 * `tests/auth.test.ts`-style fragment-sweeping to check, because there is no string to leak.
 */

import type { Narrowing } from './tokenNarrowing'

const IDENTITY_ERROR_CODE = 'identity_error'

/** A refusal from `/auth/*`, `/users/*` or `/api/v1/tokens` — kaya's error shape, same as `ApiError`
 * but kept as its own class: this seam has no bearer to be "missing", so `ApiError.isUnauthenticated`
 * meaning "no credential in this tab" would be the wrong claim for a caller who is simply logged
 * out. */
export class IdentityError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'IdentityError'
    this.status = status
  }

  get isUnauthenticated(): boolean {
    return this.status === 401
  }
}

export interface CurrentUser {
  id: string
  email: string
}

export type TokenScope = 'read' | 'write' | 'write-no-delete'

export interface TokenSummary {
  id: number
  name: string
  token_prefix: string
  scope: TokenScope
  created_at: string
  last_used_at: string | null
  expires_at: string | null
  /** ADR 0020: absent or `null`/`true` is an un-narrowed token, which every older one is. */
  workspace_allow?: number[] | null
  allow_personal?: boolean
}

/** Only ever present on the response to {@link createToken} — see that function's own note. */
export interface CreatedToken extends TokenSummary {
  token: string
}

export interface IdentityRequestOptions {
  /** Injectable for tests. Defaults to the ambient `fetch`. */
  fetchImpl?: typeof fetch
  signal?: AbortSignal
}

async function identityRequest<T>(
  path: string,
  init: RequestInit,
  options: IdentityRequestOptions = {},
): Promise<T> {
  const doFetch = options.fetchImpl ?? globalThis.fetch
  const response = await doFetch(path, {
    ...init,
    headers: { Accept: 'application/json', ...init.headers },
    signal: options.signal,
    // Same-origin by construction (ADR 0010): this is what lets the browser attach the session
    // cookie kaya's own `/auth/github/callback` set, with no CORS surface to configure.
    credentials: 'same-origin',
  })

  if (response.status === 204) {
    return null as T
  }

  const text = await response.text()
  const payload: unknown = text === '' ? null : safeParse(text)

  if (!response.ok) {
    const message = errorMessage(payload) ?? `${IDENTITY_ERROR_CODE}: ${response.status}`
    throw new IdentityError(response.status, message)
  }

  return payload as T
}

function safeParse(text: string): unknown {
  try {
    return JSON.parse(text) as unknown
  } catch {
    return null
  }
}

function errorMessage(payload: unknown): string | null {
  if (payload === null || typeof payload !== 'object' || !('error' in payload)) {
    return null
  }
  const error = (payload as { error: unknown }).error

  // kaya's own shape: `{"error": {"code", "message", ...}}`.
  if (typeof error === 'object' && error !== null) {
    const message = (error as { message?: unknown }).message
    return typeof message === 'string' ? message : null
  }

  // RFC 6749 §5.2's flat shape — `{"error": "<code>", "error_description": "..."}` — the wire
  // format `/auth/authorize*`/`/auth/register` speak (ADR 0014), never kaya's own nested one, for
  // the same reason `app/identity/oauth_authorize_router.py`'s module docstring gives: this is
  // OAuth protocol surface, not this codebase's own REST convention.
  if (typeof error === 'string') {
    const description = (payload as { error_description?: unknown }).error_description
    return typeof description === 'string' ? description : error
  }

  return null
}

/**
 * Who the current cookie session is, or `null` if there isn't one.
 *
 * `null` rather than a thrown `401` for the one call site (`Tokens.svelte`'s mount check) that asks
 * this precisely to decide *whether* to show a sign-in prompt — the same shape KAN-555's landing
 * state gave `credentialState()` for the bearer seam, so a logged-out visitor is an expected state
 * to render rather than a caught exception to recover from.
 */
export async function fetchCurrentUser(options: IdentityRequestOptions = {}): Promise<CurrentUser | null> {
  try {
    return await identityRequest<CurrentUser>('/users/me', { method: 'GET' }, options)
  } catch (error) {
    if (error instanceof IdentityError && error.isUnauthenticated) {
      return null
    }
    throw error
  }
}

/**
 * The GitHub OAuth authorization URL to send the browser to.
 *
 * Returns the URL rather than navigating itself — pandan's own build (ADR 0011's "build-revealed
 * detail") found the same shape necessary: `GET /auth/github/authorize` answers `{
 * "authorization_url": … }`, JSON, not a redirect, so the caller does the
 * `window.location.assign(...)` explicitly. Kept as two steps here for the same reason: a bare
 * `<a href="/auth/github/authorize">` would GET the JSON, not the redirect a person expects.
 */
export async function githubLoginUrl(options: IdentityRequestOptions = {}): Promise<string> {
  const { authorization_url: url } = await identityRequest<{ authorization_url: string }>(
    '/auth/github/authorize',
    { method: 'GET' },
    options,
  )
  return url
}

/** Ends the cookie session — a `kaya_session` row delete on the backend, i.e. instant revocation. */
export async function logout(options: IdentityRequestOptions = {}): Promise<void> {
  await identityRequest<null>('/auth/logout', { method: 'POST' }, options)
}

export async function listTokens(options: IdentityRequestOptions = {}): Promise<TokenSummary[]> {
  return identityRequest<TokenSummary[]>('/api/v1/tokens', { method: 'GET' }, options)
}

export interface CreateTokenInput {
  name: string
  scope?: TokenScope
}

/** The raw secret is on **this** response only (`CreatedToken.token`) — never again, not even on a
 * subsequent {@link listTokens} read. The caller must show and let the user copy it now. */
export async function createToken(
  input: CreateTokenInput,
  options: IdentityRequestOptions = {},
): Promise<CreatedToken> {
  return identityRequest<CreatedToken>(
    '/api/v1/tokens',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    },
    options,
  )
}

export async function revokeToken(id: number, options: IdentityRequestOptions = {}): Promise<void> {
  await identityRequest<null>(`/api/v1/tokens/${id}`, { method: 'DELETE' }, options)
}

// --- Device-flow consent (ADR 0013, KAN-1743) --------------------------------------------------

export type DeviceAuthorizationStatus = 'pending' | 'approved' | 'denied'

export interface DeviceAuthorization {
  user_code: string
  status: DeviceAuthorizationStatus
  requested_scope: TokenScope
  expires_at: string
  /** What the CLI asked to be narrowed to (ADR 0020); the consent screen pre-selects it. */
  workspace_allow?: number[] | null
  allow_personal?: boolean
}

/** `GET /auth/device/{userCode}`: what was requested, and whether it is still waiting on a human.
 * A code that does not exist or has expired rejects with a `404` `IdentityError`, same as any
 * other refusal here — there is no `null` case the way `fetchCurrentUser` has one, because an
 * absent code is not an expected steady state the way "not signed in" is. */
export async function getDeviceAuthorization(
  userCode: string,
  options: IdentityRequestOptions = {},
): Promise<DeviceAuthorization> {
  return identityRequest<DeviceAuthorization>(
    `/auth/device/${encodeURIComponent(userCode)}`,
    { method: 'GET' },
    options,
  )
}

/** `narrowing` (ADR 0020) is the person's final choice on the consent screen; left out, the one the
 * CLI asked for stands. */
export async function approveDeviceAuthorization(
  userCode: string,
  options: IdentityRequestOptions & { narrowing?: Narrowing } = {},
): Promise<DeviceAuthorization> {
  const { narrowing, ...request } = options
  return identityRequest<DeviceAuthorization>(
    `/auth/device/${encodeURIComponent(userCode)}/approve`,
    narrowing === undefined
      ? { method: 'POST' }
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(narrowing),
        },
    request,
  )
}

/** The workspaces the signed-in account belongs to, for the consent screen's picker. Read with the
 * cookie session (the consent pages have no bearer), unlike `lib/workspaces.ts`'s own call. */
export async function listAccountWorkspaces(
  options: IdentityRequestOptions = {},
): Promise<{ id: number; name: string }[]> {
  return identityRequest<{ id: number; name: string }[]>(
    '/api/v1/workspaces',
    { method: 'GET' },
    options,
  )
}

export async function denyDeviceAuthorization(
  userCode: string,
  options: IdentityRequestOptions = {},
): Promise<DeviceAuthorization> {
  return identityRequest<DeviceAuthorization>(
    `/auth/device/${encodeURIComponent(userCode)}/deny`,
    { method: 'POST' },
    options,
  )
}

// --- authorization_code+PKCE consent (ADR 0014, KAN-1744) ---------------------------------------

/** The OAuth params a browser-embedded client's redirect carries — read from `location.search` by
 * `DeviceApproval.svelte`'s own second entry path, never constructed here. Mirrors the backend's
 * `AuthorizeParams` field for field. */
export interface AuthorizeParams {
  client_id: string
  redirect_uri: string
  code_challenge: string
  code_challenge_method: string
  resource: string
  scope: TokenScope
  state: string | null
  /** ADR 0020, sent on approve only; never part of the query string. */
  workspace_allow?: number[] | null
  allow_personal?: boolean
}

export interface AuthorizeInfo {
  client_name: string | null
  requested_scope: TokenScope
  resource: string
}

export interface AuthorizeRedirect {
  redirect_to: string
}

function authorizeQuery(params: AuthorizeParams): string {
  const query = new URLSearchParams({
    client_id: params.client_id,
    redirect_uri: params.redirect_uri,
    code_challenge: params.code_challenge,
    code_challenge_method: params.code_challenge_method,
    resource: params.resource,
    scope: params.scope,
  })
  if (params.state !== null) {
    query.set('state', params.state)
  }
  return query.toString()
}

/** `GET /auth/authorize/info`: which client is asking, for what scope/resource. Re-validates
 * everything `GET /auth/authorize` did rather than trusting the URL alone — there is no persisted
 * row for this flow until approval. */
export async function getAuthorizeInfo(
  params: AuthorizeParams,
  options: IdentityRequestOptions = {},
): Promise<AuthorizeInfo> {
  return identityRequest<AuthorizeInfo>(
    `/auth/authorize/info?${authorizeQuery(params)}`,
    { method: 'GET' },
    options,
  )
}

/** Mints a short-lived, single-use authorization code and returns the URL to navigate the browser
 * to — a real top-level navigation back to the requesting app, off kaya's own UI entirely (unlike
 * device flow's approve, which resolves in place). */
export async function approveAuthorize(
  params: AuthorizeParams,
  options: IdentityRequestOptions = {},
): Promise<AuthorizeRedirect> {
  return identityRequest<AuthorizeRedirect>(
    '/auth/authorize/approve',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    },
    options,
  )
}

export async function denyAuthorize(
  params: AuthorizeParams,
  options: IdentityRequestOptions = {},
): Promise<AuthorizeRedirect> {
  return identityRequest<AuthorizeRedirect>(
    '/auth/authorize/deny',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    },
    options,
  )
}
