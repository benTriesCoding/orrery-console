// A small stateful fake of the backend's auth, meta and region endpoints (plus an empty
// network for the live map: no stops, no service areas, and zero KPIs and charts; empty fleet
// and trip lists; and no schedules), for tests that render the whole app.
// Users carry the real role permissions of requirements 8.1 (copied from the backend's ROLE_DEFAULTS),
// so sidebar and route tests match what the server would allow.
import type { Me, PasswordChangeIn, PreferencesIn, Region } from "../api/types";
import {
  authSession,
  type FetchHandler,
  jsonResponse,
  META_CONFIG,
  problemResponse,
  routeFetch,
} from "./fetch";
import { kpis } from "./live";
import { statsCharts } from "./stats";

export const REGION_DJ: Region = {
  id: "region-dj",
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  external_ref: null,
  code: "DJ",
  name: { en: "Daejeon Demo", ko: "대전 데모" },
  country_code: "KR",
  timezone: "Asia/Seoul",
  default_locale: "ko",
  currency: "KRW",
  distance_unit: "km",
  phone_country_code: "+82",
  minor_age_threshold: 19,
  map_center: { lat: 36.37, lng: 127.35 },
  map_zoom: 14,
  is_active: true,
  plate_pattern: null,
  first_day_of_week: 6,
};

/** A second, made-up region for region-switching tests. */
export const REGION_TB: Region = {
  ...REGION_DJ,
  id: "region-tb",
  code: "TB",
  name: { en: "Test Region B", ko: "테스트 지역 B" },
};

const PERMISSIONS = {
  admin: [
    "accounts.create",
    "accounts.delete",
    "accounts.edit",
    "accounts.view",
    "administration.create",
    "administration.delete",
    "administration.edit",
    "administration.view",
    "app_content.create",
    "app_content.delete",
    "app_content.edit",
    "app_content.view",
    "customer_center.create",
    "customer_center.delete",
    "customer_center.edit",
    "customer_center.export",
    "customer_center.view",
    "dashboard.view",
    "fleet.create",
    "fleet.delete",
    "fleet.edit",
    "fleet.export",
    "fleet.view",
    "map.create",
    "map.delete",
    "map.edit",
    "map.export",
    "map.view",
    "operations.create",
    "operations.delete",
    "operations.edit",
    "operations.export",
    "operations.view",
    "passengers.create",
    "passengers.delete",
    "passengers.edit",
    "passengers.export",
    "passengers.view",
    "pii.reveal",
    "statistics.export",
    "statistics.view",
  ],
  region: [
    "administration.view",
    "app_content.view",
    "customer_center.view",
    "dashboard.view",
    "fleet.export",
    "fleet.view",
    "map.view",
    "operations.export",
    "operations.view",
    "passengers.view",
    "statistics.export",
    "statistics.view",
  ],
  operator: [
    "administration.view",
    "dashboard.view",
    "fleet.create",
    "fleet.delete",
    "fleet.edit",
    "fleet.export",
    "fleet.view",
    "map.view",
    "operations.export",
    "operations.view",
    "statistics.view",
  ],
  counselor: [
    "customer_center.create",
    "customer_center.delete",
    "customer_center.edit",
    "customer_center.view",
    "dashboard.view",
    "fleet.view",
    "map.view",
    "operations.view",
    "passengers.create",
    "passengers.delete",
    "passengers.edit",
    "passengers.view",
  ],
} satisfies Record<Me["role"], string[]>;

function demoUser(role: Me["role"], displayName: string): Me {
  return {
    id: `user-${role}`,
    username: `demo.${role}`,
    display_name: displayName,
    role,
    region_ids: role === "admin" ? [] : [REGION_DJ.id],
    default_region_id: REGION_DJ.id,
    affiliation_operator_id: role === "operator" ? "operator-hanbit" : null,
    locale: "en",
    permissions: PERMISSIONS[role],
    must_change_password: false,
  };
}

export const USERS = {
  admin: demoUser("admin", "Demo Admin"),
  region: demoUser("region", "Demo Region Officer"),
  operator: demoUser("operator", "Demo Operator Staff"),
  counselor: demoUser("counselor", "Demo Counselor"),
};

/** An empty page of a list endpoint. */
export function emptyPage() {
  return { items: [], total: 0, page: 1, page_size: 20 };
}

interface FakeBackendOptions {
  user?: Me;
  loggedIn?: boolean;
  regions?: Region[];
  extra?: Record<string, FetchHandler>;
}

/** The current password the fake accepts in POST /auth/me/password. */
export const CURRENT_PASSWORD = "secret-password";

/**
 * Install the fake backend. Login logs in `user`; logout, preference and password changes
 * update the fake session. The returned object records the bodies of PATCH
 * /auth/me/preferences and POST /auth/me/password, and holds the favorites (empty at first;
 * tests may fill it before rendering).
 */
export function fakeBackend({
  user = USERS.admin,
  loggedIn = true,
  regions = [REGION_DJ],
  extra = {},
}: FakeBackendOptions = {}) {
  let session: Me | null = loggedIn ? user : null;
  const preferences: PreferencesIn[] = [];
  const passwordChanges: PasswordChangeIn[] = [];
  /** The starred page keys, as PUT /auth/me/favorites last set them. */
  const favorites: string[] = [];

  routeFetch({
    "GET /api/v1/meta/config": () => jsonResponse(META_CONFIG),
    "GET /api/v1/auth/me": () =>
      session ? jsonResponse(authSession(session)) : problemResponse(401, "unauthenticated"),
    "POST /api/v1/auth/login": () => {
      session = user;
      return jsonResponse(authSession(session));
    },
    "POST /api/v1/auth/logout": () => {
      session = null;
      return new Response(null, { status: 204 });
    },
    "GET /api/v1/regions": () => jsonResponse(regions),
    "PATCH /api/v1/auth/me/preferences": async (request) => {
      const body = (await request.json()) as PreferencesIn;
      preferences.push(body);
      if (!session) {
        return problemResponse(401, "unauthenticated");
      }
      session = {
        ...session,
        ...(body.locale ? { locale: body.locale } : {}),
        ...(body.default_region_id ? { default_region_id: body.default_region_id } : {}),
      };
      return jsonResponse(authSession(session));
    },
    "POST /api/v1/auth/me/password": async (request) => {
      const body = (await request.json()) as PasswordChangeIn;
      passwordChanges.push(body);
      if (!session) {
        return problemResponse(401, "unauthenticated");
      }
      if (body.current_password !== CURRENT_PASSWORD) {
        return problemResponse(422, "validation", {
          errors: [{ field: "current_password", message: "wrong", code: "wrong_password" }],
        });
      }
      session = { ...session, must_change_password: false };
      return jsonResponse(authSession(session));
    },
    "GET /api/v1/auth/me/favorites": () => jsonResponse({ page_keys: favorites }),
    "PUT /api/v1/auth/me/favorites": async (request) => {
      const body = (await request.json()) as { page_keys: string[] };
      favorites.splice(0, favorites.length, ...body.page_keys);
      return jsonResponse({ page_keys: favorites });
    },
    "GET /api/v1/stops": () => jsonResponse({ items: [], total: 0, page: 1, page_size: 100 }),
    "GET /api/v1/service-areas": () =>
      jsonResponse({ items: [], total: 0, page: 1, page_size: 100 }),
    "GET /api/v1/stats/kpis": () => jsonResponse(kpis(0)),
    "GET /api/v1/stats/charts": () => jsonResponse(statsCharts()),
    "GET /api/v1/operators": () => jsonResponse(emptyPage()),
    "GET /api/v1/vehicles": () => jsonResponse(emptyPage()),
    "GET /api/v1/suspensions/in-effect": () => jsonResponse([]),
    "GET /api/v1/trips": () => jsonResponse(emptyPage()),
    "GET /api/v1/schedules": () => jsonResponse([]),
    ...extra,
  });

  return { preferences, passwordChanges, favorites };
}
