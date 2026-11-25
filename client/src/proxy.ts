// SPDX-License-Identifier: AGPL-3.0-or-later
import { type NextRequest, NextResponse } from 'next/server';
import { createMiddleware } from 'zephyrex';
import appConfig from './zephyrex.config';

// The framework's auth middleware (session check against the configured API,
// private routes, invitation links) plus any extension-provided middleware.
const middleware = createMiddleware(appConfig);

// The hosted build reaches the server through the middleware's runtime proxy (client-framework d387cbc), not a
// next.config rewrite, so its API paths must reach the middleware (build77 on dev, 2026-11-25: with /api excluded from
// the matcher, every /api/v1 call answered 404). The lite edition answers /api itself, so its API calls go straight to
// its route handlers, unguarded, as before. The variant is fixed at build.
const HOSTED = process.env.NEXT_PUBLIC_RPG_AI_VARIANT === 'saas';

export default function proxy(req: NextRequest): Promise<NextResponse> | NextResponse {
  if (!HOSTED && req.nextUrl.pathname.startsWith('/api/')) return NextResponse.next();
  return middleware(req);
}

export const config = {
  // The API paths (the hosted build's proxy), and every page but Next internals and the health probe (app/healthz),
  // which answers without the session check.
  matcher: ['/api/v1/:path*', '/api/graphql', '/((?!api|healthz|_next/static|_next/image|favicon.ico).*)'],
};
