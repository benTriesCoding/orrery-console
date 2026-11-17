// Query hooks: one per piece of server data. Pages call these instead of fetching directly,
// so the same data is fetched once and shared. More hooks are added as pages need them.
//
// Convention for region-scoped data (Phases 4-5): put the region ID in the query key,
// e.g. ["vehicles", regionId, filters], so switching region re-scopes the data (FR-SHELL-04).
import {
  keepPreviousData,
  skipToken,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api, unwrap } from "./client";
import type {
  AccountIn,
  AppVersionIn,
  AppVersionListQuery,
  AccountListQuery,
  AccountUpdate,
  BulkIn,
  CallCancelIn,
  CallIn,
  CallListQuery,
  DriverIn,
  DriverListQuery,
  DriverUpdate,
  ArticleListQuery,
  FaqIn,
  FaqUpdate,
  HomeContentIn,
  HomeContentUpdate,
  InquiryListQuery,
  NoticeIn,
  NoticeListQuery,
  NoticeUpdate,
  OrderedListQuery,
  OperatingRulesIn,
  OperatorDetails,
  OperatorListQuery,
  OperatorUpdate,
  PassengerIn,
  PassengerListQuery,
  PasswordChangeIn,
  PermissionsIn,
  PopupIn,
  PopupUpdate,
  PeriodName,
  PreferencesIn,
  AreaImportResult,
  Schemas,
  ServiceArea,
  ServiceAreaIn,
  ServiceAreaListQuery,
  ScheduledChangeDetail,
  ScheduledChangeListQuery,
  ScheduledChangeType,
  SuspensionIn,
  SuspensionListQuery,
  SuspensionUpdate,
  ServiceAreaUpdate,
  StatsFilter,
  Stop,
  StopIn,
  StopListQuery,
  StopUpdate,
  TripListQuery,
  TripReplayQuery,
  VehicleIn,
  VehicleListQuery,
  VehicleStatus,
  VehicleUpdate,
} from "./types";

/** Cache keys; one place, so a key is never misspelt between reading and refreshing. */
export const queryKeys = {
  metaConfig: ["meta", "config"] as const,
  regions: ["regions"] as const,
  /** The logged-in user's starred pages (FR-SHELL-02). */
  favorites: (userId: string) => ["favorites", userId] as const,
  /** Every stop query of a region (the maps' list and the Stops page), for refreshing. */
  stopsOf: (regionId: string) => ["stops", regionId] as const,
  stops: (regionId: string) => ["stops", regionId, "all"] as const,
  stopList: (regionId: string, params: StopListQuery) =>
    ["stops", regionId, "list", params] as const,
  /** Every service-area query of a region (the map's list and the page's), for refreshing. */
  serviceAreasOf: (regionId: string) => ["service-areas", regionId] as const,
  serviceAreas: (regionId: string) => ["service-areas", regionId, "all"] as const,
  serviceAreaList: (regionId: string, params: ServiceAreaListQuery) =>
    ["service-areas", regionId, "list", params] as const,
  kpis: (regionId: string, period: PeriodName) => ["kpis", regionId, period] as const,
  kpiRange: (regionId: string, filter: StatsFilter) => ["kpis", regionId, "range", filter] as const,
  statsCharts: (regionId: string, filter: StatsFilter) =>
    ["stats-charts", regionId, filter] as const,
  /** Every operator query of a region (also the prefix of the lists), for refreshing. */
  operators: (regionId: string) => ["operators", regionId] as const,
  operatorList: (regionId: string, params: OperatorListQuery) =>
    ["operators", regionId, "list", params] as const,
  /** Every vehicle query of a region (lists and single vehicles), for refreshing after a write. */
  vehiclesOf: (regionId: string) => ["vehicles", regionId] as const,
  vehicles: (regionId: string, params: VehicleListQuery) =>
    ["vehicles", regionId, "list", params] as const,
  trips: (regionId: string, params: TripListQuery) => ["trips", regionId, params] as const,
  tripReplay: (regionId: string, params: TripReplayQuery | null) =>
    ["trips", regionId, "replay", params] as const,
  /** An operator's schedule versions, and the schedule in effect on a day (FR-OPS-01..03). */
  scheduleVersions: (regionId: string, operatorId: string) =>
    ["schedules", regionId, operatorId, "versions"] as const,
  schedule: (regionId: string, operatorId: string, on: string) =>
    ["schedules", regionId, operatorId, "on", on] as const,
  /** Every driver query of a region, for refreshing after a write. */
  driversOf: (regionId: string) => ["drivers", regionId] as const,
  drivers: (regionId: string, params: DriverListQuery) =>
    ["drivers", regionId, "list", params] as const,
  /** Every scheduled-change query of a region (FR-ADM-01), for refreshing after a write. */
  scheduledChangesOf: (regionId: string) => ["scheduled-changes", regionId] as const,
  scheduledChanges: (regionId: string, params: ScheduledChangeListQuery) =>
    ["scheduled-changes", regionId, "list", params] as const,
  scheduledChange: (regionId: string, id: string) =>
    ["scheduled-changes", regionId, "one", id] as const,
  /** Every suspension query of a region (FR-ADM-02/03), for refreshing after a write. */
  suspensionsOf: (regionId: string) => ["suspensions", regionId] as const,
  suspensions: (regionId: string, params: SuspensionListQuery) =>
    ["suspensions", regionId, "list", params] as const,
  suspensionsInEffect: (regionId: string) => ["suspensions", regionId, "in-effect"] as const,
  /** Every operator's operating rules in a region (FR-OPS-15). */
  operatingRules: (regionId: string) => ["operating-rules", regionId] as const,
  /** Every passenger query of a region (lists, one passenger's calls), for refreshing. */
  passengersOf: (regionId: string) => ["passengers", regionId] as const,
  passengers: (regionId: string, params: PassengerListQuery) =>
    ["passengers", regionId, "list", params] as const,
  passengerCalls: (regionId: string, passengerId: string, page: number) =>
    ["passengers", regionId, passengerId, "calls", page] as const,
  /** Every call query of a region, for refreshing after a registration or cancellation. */
  callsOf: (regionId: string) => ["calls", regionId] as const,
  calls: (regionId: string, params: CallListQuery) => ["calls", regionId, "list", params] as const,
  /** Every inquiry query of a region, for refreshing after an answer. */
  inquiriesOf: (regionId: string) => ["inquiries", regionId] as const,
  inquiries: (regionId: string, params: InquiryListQuery) =>
    ["inquiries", regionId, "list", params] as const,
  passengerInquiries: (regionId: string, passengerId: string, page: number) =>
    ["inquiries", regionId, "passenger", passengerId, page] as const,
  /** Everything of one kind of app content in a region: its lists, categories, Publish state. */
  contentOf: (kind: ContentKind, regionId: string) => ["content", kind, regionId] as const,
  contentList: (kind: ContentKind, regionId: string, params: Record<string, unknown>) =>
    ["content", kind, regionId, "list", params] as const,
  publication: (kind: OrderedKind, regionId: string) =>
    ["content", kind, regionId, "publication"] as const,
  /** Every app-version query of a region (the list and the current versions). */
  appVersionsOf: (regionId: string) => ["app-versions", regionId] as const,
  appVersions: (regionId: string, params: AppVersionListQuery) =>
    ["app-versions", regionId, "list", params] as const,
  currentAppVersions: (regionId: string) => ["app-versions", regionId, "current"] as const,
  categories: (kind: ArticleKind, regionId: string, locale?: string) =>
    ["content", kind, regionId, "categories", locale ?? "all"] as const,
  /** Every admin-account query (accounts are not region-scoped), for refreshing after a write. */
  accountsAll: ["accounts"] as const,
  accounts: (params: AccountListQuery) => ["accounts", "list", params] as const,
  accountPermissions: (id: string) => ["accounts", "permissions", id] as const,
};

/** The largest page the API serves (requirements 7.1); the map loads every stop page by page. */
const MAX_PAGE_SIZE = 100;

/** Brand, languages, map tiles and provider capabilities (public; no login needed). */
export function useMetaConfig() {
  return useQuery({
    queryKey: queryKeys.metaConfig,
    queryFn: () => unwrap(api.GET("/api/v1/meta/config")),
    staleTime: Infinity, // changes only when the server restarts with a new .env
  });
}

/** The regions the logged-in user may work in (admins: all). */
export function useRegions() {
  return useQuery({
    queryKey: queryKeys.regions,
    queryFn: () => unwrap(api.GET("/api/v1/regions")),
    staleTime: 5 * 60_000,
  });
}

/** Save the user's default region and/or language; resolves to the updated AuthSession. */
export function useUpdatePreferences() {
  return useMutation({
    mutationFn: (body: PreferencesIn) => unwrap(api.PATCH("/api/v1/auth/me/preferences", { body })),
  });
}

/**
 * Change your own password (POST /auth/me/password, D-135); resolves to the updated
 * AuthSession, whose user no longer has to change the password.
 */
export function useChangePassword() {
  return useMutation({
    mutationFn: (body: PasswordChangeIn) => unwrap(api.POST("/api/v1/auth/me/password", { body })),
  });
}

/** The pages the user starred (GET /auth/me/favorites), in the order they were starred. */
export function useFavorites(userId: string) {
  return useQuery({
    queryKey: queryKeys.favorites(userId),
    queryFn: async () => (await unwrap(api.GET("/api/v1/auth/me/favorites"))).page_keys,
    staleTime: Infinity, // only this user changes it, through useSaveFavorites
  });
}

/**
 * Replace the starred pages (PUT /auth/me/favorites). The new list shows at once; if the
 * server refuses it, the previous list comes back and the error goes to the caller.
 */
export function useSaveFavorites(userId: string) {
  const client = useQueryClient();
  const key = queryKeys.favorites(userId);
  return useMutation({
    mutationFn: async (pageKeys: string[]) =>
      (await unwrap(api.PUT("/api/v1/auth/me/favorites", { body: { page_keys: pageKeys } })))
        .page_keys,
    onMutate: async (pageKeys) => {
      await client.cancelQueries({ queryKey: key });
      const previous = client.getQueryData<string[]>(key);
      client.setQueryData(key, pageKeys);
      return { previous };
    },
    onError: (_error, _pageKeys, context) => client.setQueryData(key, context?.previous),
    onSuccess: (saved) => client.setQueryData(key, saved),
  });
}

/** Every stop of the region, for maps (all pages of GET /stops, in code order). */
export function useAllStops(regionId: string) {
  return useQuery({
    queryKey: queryKeys.stops(regionId),
    queryFn: async () => {
      const stops: Stop[] = [];
      for (let page = 1; ; page += 1) {
        const result = await unwrap(
          api.GET("/api/v1/stops", {
            params: { query: { region_id: regionId, page, page_size: MAX_PAGE_SIZE } },
          }),
        );
        stops.push(...result.items);
        if (result.items.length === 0 || stops.length >= result.total) {
          return stops;
        }
      }
    },
    staleTime: 60_000,
  });
}

/** One page of stops (GET /stops), for the Stops page (FR-MAP-05). */
export function useStops(regionId: string, params: StopListQuery) {
  return useQuery({
    queryKey: queryKeys.stopList(regionId, params),
    queryFn: () =>
      unwrap(api.GET("/api/v1/stops", { params: { query: { ...params, region_id: regionId } } })),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

/**
 * Place, edit and move stops (FR-MAP-07); each refreshes every stop query of the region (the
 * Stops page, and the maps' full list).
 */
export function useStopWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.stopsOf(regionId) });
  const query = { region_id: regionId };

  const create = useMutation({
    mutationFn: (body: StopIn) => unwrap(api.POST("/api/v1/stops", { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: StopUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/stops/{stop_id}", {
          params: { path: { stop_id: id }, query },
          body,
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update };
}

/** Every service area of the region, for maps (all pages of GET /service-areas, by kind). */
export function useServiceAreas(regionId: string) {
  return useQuery({
    queryKey: queryKeys.serviceAreas(regionId),
    queryFn: async () => {
      const areas: ServiceArea[] = [];
      for (let page = 1; ; page += 1) {
        const result = await unwrap(
          api.GET("/api/v1/service-areas", {
            params: { query: { region_id: regionId, page, page_size: MAX_PAGE_SIZE } },
          }),
        );
        areas.push(...result.items);
        if (result.items.length === 0 || areas.length >= result.total) {
          return areas;
        }
      }
    },
    staleTime: 60_000,
  });
}

/** One page of service areas (GET /service-areas), for the Service areas page (FR-MAP-01). */
export function useServiceAreaList(regionId: string, params: ServiceAreaListQuery) {
  return useQuery({
    queryKey: queryKeys.serviceAreaList(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/service-areas", {
          params: { query: { ...params, region_id: regionId } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/**
 * Register, edit and import service areas (FR-MAP-01..03); each refreshes every area query of
 * the region, so the live map follows a change of "show on map" or of a polygon. An import
 * with dryRun only checks the file and answers the plan.
 */
export function useServiceAreaWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.serviceAreasOf(regionId) });
  const query = { region_id: regionId };
  // The generated body types keep GeoJSON positions as [lng, lat] tuples; the client's own
  // types use plain number arrays (AreaGeometry). The JSON sent is the same.
  type Body = Schemas["ServiceAreaIn"];
  type Patch = Schemas["ServiceAreaUpdate"];

  const create = useMutation({
    mutationFn: (body: ServiceAreaIn) =>
      unwrap(api.POST("/api/v1/service-areas", { params: { query }, body: body as Body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: ServiceAreaUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/service-areas/{area_id}", {
          params: { path: { area_id: id }, query },
          body: body as Patch,
        }),
      ),
    onSuccess: refresh,
  });
  const importFile = useMutation({
    mutationFn: async ({ file, dryRun }: { file: File; dryRun: boolean }) =>
      (await unwrap(
        api.POST("/api/v1/service-areas/import", {
          params: { query: { ...query, dry_run: dryRun } },
          // OpenAPI types a file as a string; the request sends the File as form data.
          body: { file: "" },
          bodySerializer: () => {
            const data = new FormData();
            data.append("file", file);
            return data;
          },
        }),
      )) as AreaImportResult,
    onSuccess: (_result, { dryRun }) => (dryRun ? undefined : refresh()),
  });
  return { create, update, importFile };
}

/** The region's KPIs for today, this week or this month (GET /stats/kpis, FR-DASH-05). */
export function useKpis(regionId: string, period: PeriodName) {
  return useQuery({
    queryKey: queryKeys.kpis(regionId, period),
    queryFn: () =>
      unwrap(api.GET("/api/v1/stats/kpis", { params: { query: { region_id: regionId, period } } })),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000, // today also updates every 30 s from the live kpi_tick
  });
}

/** The region's KPIs for a date range, both days included (the Statistics page, FR-STAT-02). */
export function useKpiRange(regionId: string, filter: StatsFilter) {
  return useQuery({
    queryKey: queryKeys.kpiRange(regionId, filter),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/stats/kpis", { params: { query: { ...filter, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData, // the previous figures stay while new dates load
    staleTime: 60_000,
  });
}

/** The Statistics charts for a period and, optionally, one operator (FR-STAT-04/05). */
export function useStatsCharts(regionId: string, filter: StatsFilter) {
  return useQuery({
    queryKey: queryKeys.statsCharts(regionId, filter),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/stats/charts", { params: { query: { ...filter, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData, // the previous charts stay while new dates load
    staleTime: 60_000,
  });
}

// ---------------------------------------------------------------- fleet (Phase 5)

/** The region's operators, for filters and forms (GET /operators; operators see their own). */
export function useOperators(regionId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.operators(regionId ?? ""),
    // No region yet (e.g. an account form before a region is chosen): nothing to load.
    queryFn: regionId
      ? () =>
          unwrap(
            api.GET("/api/v1/operators", {
              params: { query: { region_id: regionId, page_size: MAX_PAGE_SIZE } },
            }),
          )
      : skipToken,
    staleTime: 5 * 60_000,
  });
}

/** One page of operators (GET /operators), for the Operators page. */
export function useOperatorList(regionId: string, params: OperatorListQuery) {
  return useQuery({
    queryKey: queryKeys.operatorList(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/operators", { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/**
 * Register and edit operators and upload their licence file; each refreshes the region's
 * operator queries (the Operators page and every operator filter).
 */
export function useOperatorWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.operators(regionId) });
  const query = { region_id: regionId };

  const create = useMutation({
    mutationFn: (body: OperatorDetails) =>
      unwrap(api.POST("/api/v1/operators", { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: OperatorUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/operators/{operator_id}", {
          params: { path: { operator_id: id }, query },
          body,
        }),
      ),
    onSuccess: refresh,
  });
  const uploadLicense = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      unwrap(
        api.PUT("/api/v1/operators/{operator_id}/license", {
          params: { path: { operator_id: id }, query },
          // OpenAPI types a file as a string; the request sends the File as form data.
          body: { file: "" },
          bodySerializer: () => {
            const data = new FormData();
            data.append("file", file);
            return data;
          },
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update, uploadLicense };
}

/** One page of vehicles (GET /vehicles). The previous page stays visible while the next loads. */
export function useVehicles(regionId: string, params: VehicleListQuery) {
  return useQuery({
    queryKey: queryKeys.vehicles(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/vehicles", { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Create, edit and change the status of vehicles; each refreshes the region's vehicle lists. */
export function useVehicleWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.vehiclesOf(regionId) });
  const query = { region_id: regionId };

  const create = useMutation({
    mutationFn: (body: VehicleIn) =>
      unwrap(api.POST("/api/v1/vehicles", { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: VehicleUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/vehicles/{vehicle_id}", {
          params: { path: { vehicle_id: id }, query },
          body,
        }),
      ),
    onSuccess: refresh,
  });
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: VehicleStatus }) =>
      unwrap(
        api.POST("/api/v1/vehicles/{vehicle_id}/status", {
          params: { path: { vehicle_id: id }, query },
          body: { status },
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update, setStatus };
}

/** A scheduled change's form (POST /scheduled-changes, multipart). */
export interface ScheduledChangeForm {
  change_type: ScheduledChangeType;
  file: File;
  /** When to apply it, ISO 8601 (UTC). */
  apply_at: string;
  reason: string;
  /** For a schedule: whose. */
  operator_id?: string;
}

/** Check a schedule file (POST /schedules/check, FR-OPS-04); nothing is stored. */
export function useScheduleUpload(regionId: string) {
  const check = useMutation({
    mutationFn: ({ file, operatorId }: { file: File; operatorId: string }) =>
      unwrap(
        api.POST("/api/v1/schedules/check", {
          params: { query: { region_id: regionId, operator_id: operatorId } },
          // OpenAPI types a file as a string; the request sends the File as form data.
          body: { file: "" },
          bodySerializer: () => {
            const data = new FormData();
            data.append("file", file);
            return data;
          },
        }),
      ),
  });
  const { register } = useScheduledChangeWrites(regionId);
  return { check, register };
}

/** One page of scheduled changes (GET /scheduled-changes, FR-ADM-01). */
export function useScheduledChanges(regionId: string, params: ScheduledChangeListQuery) {
  return useQuery({
    queryKey: queryKeys.scheduledChanges(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/scheduled-changes", {
          params: { query: { ...params, region_id: regionId } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** One scheduled change with what it holds (GET /scheduled-changes/{id}). */
export function useScheduledChange(regionId: string, id: string | null) {
  return useQuery({
    queryKey: queryKeys.scheduledChange(regionId, id ?? ""),
    queryFn: id
      ? async () =>
          (await unwrap(
            api.GET("/api/v1/scheduled-changes/{change_id}", {
              params: { path: { change_id: id }, query: { region_id: regionId } },
            }),
          )) as ScheduledChangeDetail
      : skipToken,
  });
}

/**
 * Register (POST, multipart), delete (DELETE) and delete the checked (POST .../bulk)
 * scheduled changes; each refreshes the region's change lists. A deleted change's own
 * query is left alone: fetching it again (its drawer is still open) would only get a 404.
 */
export function useScheduledChangeWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = (deleted: readonly string[] = []) =>
    client.invalidateQueries({
      queryKey: queryKeys.scheduledChangesOf(regionId),
      predicate: (query) =>
        !(query.queryKey[2] === "one" && deleted.includes(String(query.queryKey[3]))),
    });
  const query = { region_id: regionId };
  const remove = useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.DELETE("/api/v1/scheduled-changes/{change_id}", {
          params: { path: { change_id: id }, query },
        }),
      ),
    onSuccess: (_result, id) => refresh([id]),
  });
  const bulkDelete = useMutation({
    mutationFn: (ids: string[]) =>
      unwrap(
        api.POST("/api/v1/scheduled-changes/bulk", {
          params: { query },
          body: { action: "delete", ids },
        }),
      ),
    onSuccess: (_result, ids) => refresh(ids),
  });
  const register = useMutation({
    mutationFn: (form: ScheduledChangeForm) =>
      unwrap(
        api.POST("/api/v1/scheduled-changes", {
          params: { query: { region_id: regionId } },
          body: {
            change_type: form.change_type,
            apply_at: form.apply_at,
            reason: form.reason,
            operator_id: form.operator_id ?? null,
            file: "",
          },
          bodySerializer: () => {
            const data = new FormData();
            data.append("change_type", form.change_type);
            data.append("apply_at", form.apply_at);
            data.append("reason", form.reason);
            if (form.operator_id) {
              data.append("operator_id", form.operator_id);
            }
            data.append("file", form.file);
            return data;
          },
        }),
      ),
    onSuccess: () => refresh(),
  });
  return { register, remove, bulkDelete };
}

// ---------------------------------------------------------------- drivers (Phase 6)

/** One page of drivers (GET /drivers). */
export function useDrivers(regionId: string, params: DriverListQuery) {
  return useQuery({
    queryKey: queryKeys.drivers(regionId, params),
    queryFn: () =>
      unwrap(api.GET("/api/v1/drivers", { params: { query: { ...params, region_id: regionId } } })),
    placeholderData: keepPreviousData,
  });
}

/**
 * Register and edit drivers (also activate and deactivate: is_active); each refreshes the
 * region's driver lists.
 */
export function useDriverWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.driversOf(regionId) });
  const query = { region_id: regionId };

  const create = useMutation({
    mutationFn: (body: DriverIn) =>
      unwrap(api.POST("/api/v1/drivers", { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: DriverUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/drivers/{driver_id}", {
          params: { path: { driver_id: id }, query },
          body,
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update };
}

// ---------------------------------------------------------------- trip history (Phase 5)

/** One page of trips (GET /trips). */
export function useTrips(regionId: string, params: TripListQuery, enabled = true) {
  return useQuery({
    queryKey: queryKeys.trips(regionId, params),
    queryFn: () =>
      unwrap(api.GET("/api/v1/trips", { params: { query: { ...params, region_id: regionId } } })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** One vehicle's path, trips and stop events in a window (GET /trips/replay); null = none chosen. */
export function useTripReplay(regionId: string, params: TripReplayQuery | null) {
  return useQuery({
    queryKey: queryKeys.tripReplay(regionId, params),
    queryFn: params
      ? () =>
          unwrap(
            api.GET("/api/v1/trips/replay", {
              params: { query: { ...params, region_id: regionId } },
            }),
          )
      : skipToken, // nothing to ask for until a vehicle is chosen
    staleTime: 60_000,
  });
}

// ---------------------------------------------------------------- schedules (Phase 6)

/** An operator's schedule versions, newest first (GET /schedules); undefined = none chosen. */
export function useScheduleVersions(regionId: string, operatorId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.scheduleVersions(regionId, operatorId ?? ""),
    queryFn: operatorId
      ? () =>
          unwrap(
            api.GET("/api/v1/schedules", {
              params: { query: { region_id: regionId, operator_id: operatorId } },
            }),
          )
      : skipToken,
    staleTime: 5 * 60_000, // schedules are read-only in M1
  });
}

/** The operator's schedule in effect on a region-local day (GET /schedules/current). */
export function useSchedule(regionId: string, request: { operatorId: string; on: string } | null) {
  return useQuery({
    queryKey: queryKeys.schedule(regionId, request?.operatorId ?? "", request?.on ?? ""),
    queryFn: request
      ? () =>
          unwrap(
            api.GET("/api/v1/schedules/current", {
              params: {
                query: { region_id: regionId, operator_id: request.operatorId, on: request.on },
              },
            }),
          )
      : skipToken, // nothing to ask for until an operator and a version are known
    staleTime: 5 * 60_000,
  });
}

// ---------------------------------------------------------------- operating rules (Phase 8)

/** Each operator of the region with the rules that apply to it (GET /operating-rules). */
export function useOperatingRules(regionId: string) {
  return useQuery({
    queryKey: queryKeys.operatingRules(regionId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/operating-rules", { params: { query: { region_id: regionId } } })),
  });
}

/** Save one operator's rules (PUT /operating-rules/{id}); refreshes the region's rules. */
export function useSaveOperatingRules(regionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ operatorId, body }: { operatorId: string; body: OperatingRulesIn }) =>
      unwrap(
        api.PUT("/api/v1/operating-rules/{operator_id}", {
          params: { path: { operator_id: operatorId }, query: { region_id: regionId } },
          body,
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.operatingRules(regionId) }),
  });
}

// ---------------------------------------------------------------- passengers (Phase 8)

/** One page of passengers (GET /passengers); email and phone arrive masked. */
export function usePassengers(regionId: string, params: PassengerListQuery) {
  return useQuery({
    queryKey: queryKeys.passengers(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/passengers", { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Passengers matching a search text (2 characters or more), for choosing a caller. */
export function usePassengerSearch(regionId: string, text: string) {
  const q = text.trim();
  const params: PassengerListQuery = { q, page_size: 10 };
  return useQuery({
    queryKey: queryKeys.passengers(regionId, params),
    queryFn:
      q.length >= 2
        ? () =>
            unwrap(
              api.GET("/api/v1/passengers", {
                params: { query: { ...params, region_id: regionId } },
              }),
            )
        : skipToken,
    placeholderData: keepPreviousData,
  });
}

/** One page (10 rows) of a passenger's calls, newest first (FR-PAX-03). */
export function usePassengerCalls(regionId: string, passengerId: string, page: number) {
  return useQuery({
    queryKey: queryKeys.passengerCalls(regionId, passengerId, page),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/passengers/{passenger_id}/calls", {
          params: {
            path: { passenger_id: passengerId },
            query: { region_id: regionId, page, page_size: 10 },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/**
 * Show one passenger's full email and phone (POST /passengers/{id}/reveal, pii.reveal). The
 * server writes an audit entry for every reveal; the values are kept only in this component's
 * state, never in the query cache.
 */
export function useRevealContact(regionId: string) {
  return useMutation({
    mutationFn: (passengerId: string) =>
      unwrap(
        api.POST("/api/v1/passengers/{passenger_id}/reveal", {
          params: { path: { passenger_id: passengerId }, query: { region_id: regionId } },
        }),
      ),
  });
}

// ---------------------------------------------------------------- calls (Phase 8)

/**
 * One page of calls (GET /calls). `refresh`: reload every 30 s (the In progress tab), since
 * calls change while the simulation runs.
 */
export function useCalls(regionId: string, params: CallListQuery, refresh = false) {
  return useQuery({
    queryKey: queryKeys.calls(regionId, params),
    queryFn: () =>
      unwrap(api.GET("/api/v1/calls", { params: { query: { ...params, region_id: regionId } } })),
    placeholderData: keepPreviousData,
    refetchInterval: refresh ? 30_000 : false,
  });
}

/**
 * Staff writes of the Calls page: estimate a call (nothing stored), register it, cancel it,
 * and register a new rider. Registering and cancelling refresh the region's calls and the
 * passengers' call histories; a new rider refreshes the passenger lists.
 */
export function useCallWrites(regionId: string) {
  const client = useQueryClient();
  const query = { region_id: regionId };
  const refreshCalls = async () => {
    await client.invalidateQueries({ queryKey: queryKeys.callsOf(regionId) });
    await client.invalidateQueries({ queryKey: queryKeys.passengersOf(regionId) });
  };

  const estimate = useMutation({
    mutationFn: (body: CallIn) =>
      unwrap(api.POST("/api/v1/calls/estimate", { params: { query }, body })),
  });
  const create = useMutation({
    mutationFn: (body: CallIn) => unwrap(api.POST("/api/v1/calls", { params: { query }, body })),
    onSuccess: refreshCalls,
  });
  const cancel = useMutation({
    mutationFn: ({ id, body }: { id: string; body: CallCancelIn }) =>
      unwrap(
        api.POST("/api/v1/calls/{call_id}/cancel", {
          params: { path: { call_id: id }, query },
          body,
        }),
      ),
    onSuccess: refreshCalls,
  });
  const createPassenger = useMutation({
    mutationFn: (body: PassengerIn) =>
      unwrap(api.POST("/api/v1/passengers", { params: { query }, body })),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.passengersOf(regionId) }),
  });
  return { estimate, create, cancel, createPassenger };
}

// ---------------------------------------------------------------- inquiries (Phase 8)

/** One page of inquiries (GET /inquiries), newest first. */
export function useInquiries(regionId: string, params: InquiryListQuery) {
  return useQuery({
    queryKey: queryKeys.inquiries(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inquiries", { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** One page (10 rows) of a passenger's inquiries, newest first (FR-PAX-03). */
export function usePassengerInquiries(regionId: string, passengerId: string, page: number) {
  return useQuery({
    queryKey: queryKeys.passengerInquiries(regionId, passengerId, page),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/passengers/{passenger_id}/inquiries", {
          params: {
            path: { passenger_id: passengerId },
            query: { region_id: regionId, page, page_size: 10 },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Save the answer to an inquiry (PUT /inquiries/{id}/answer); refreshes the inquiries. */
export function useAnswerInquiry(regionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, answer }: { id: string; answer: string }) =>
      unwrap(
        api.PUT("/api/v1/inquiries/{inquiry_id}/answer", {
          params: { path: { inquiry_id: id }, query: { region_id: regionId } },
          body: { answer },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.inquiriesOf(regionId) }),
  });
}

// ---------------------------------------------------------------- app content (Phase 10)
//
// Each kind of content has the same endpoints under its own path. Kinds of one family take
// and give the same types (notices and FAQ: "articles"; banners, spot bubbles and popups:
// "ordered" content, with an image, an order and Publish), so one kind's paths stand for the
// family in the generated client's typing, and each request goes to its own kind's path. A
// kind's own fields (an FAQ's category, a popup's type and body) pass through unchanged.

/** Content written as text: notices (FR-APP-03) and FAQ (FR-APP-05). */
export type ArticleKind = "notice" | "faq";
/** Content in the rider app's order, with an image and Publish (FR-APP-01/02). */
export type OrderedKind = "banner" | "spot_bubble" | "popup";
export type ContentKind = ArticleKind | OrderedKind;

const ARTICLE_PATHS = {
  notice: {
    list: "/api/v1/content/notices",
    item: "/api/v1/content/notices/{item_id}",
  },
  faq: {
    list: "/api/v1/content/faq",
    item: "/api/v1/content/faq/{item_id}",
  },
} as const;
type NoticePaths = (typeof ARTICLE_PATHS)["notice"];

function articlePaths(kind: ArticleKind): NoticePaths {
  return ARTICLE_PATHS[kind] as unknown as NoticePaths;
}

function orderedPath(kind: OrderedKind): string {
  return { banner: "banners", spot_bubble: "spot-bubbles", popup: "popups" }[kind];
}

/** The banner paths, standing for every ordered kind's in the client's typing. */
interface BannerPaths {
  list: "/api/v1/content/banners";
  item: "/api/v1/content/banners/{item_id}";
  image: "/api/v1/content/banners/{item_id}/image";
  move: "/api/v1/content/banners/{item_id}/move";
  publication: "/api/v1/content/banners/publication";
  publish: "/api/v1/content/banners/publish";
}

function orderedPaths(kind: OrderedKind): BannerPaths {
  const base = `/api/v1/content/${orderedPath(kind)}`;
  return {
    list: base,
    item: `${base}/{item_id}`,
    image: `${base}/{item_id}/image`,
    move: `${base}/{item_id}/move`,
    publication: `${base}/publication`,
    publish: `${base}/publish`,
  } as unknown as BannerPaths;
}

/** One page of notices or FAQ (newest first unless sorted). */
export function useArticles(kind: ArticleKind, regionId: string, params: ArticleListQuery) {
  return useQuery({
    queryKey: queryKeys.contentList(kind, regionId, params),
    queryFn: () =>
      unwrap(
        api.GET(articlePaths(kind).list, {
          params: { query: { ...params, region_id: regionId } as NoticeListQuery },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** The FAQ categories in use in the region, for the filter and the form's suggestions. */
export function useFaqCategories(regionId: string, { enabled = true, locale = "" } = {}) {
  return useQuery({
    queryKey: queryKeys.categories("faq", regionId, locale || undefined),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/content/faq/categories", {
          params: { query: { region_id: regionId, ...(locale ? { locale } : {}) } },
        }),
      ),
    enabled,
  });
}

/** Register, edit or delete a notice or an FAQ item; each refreshes that kind's lists. */
export function useArticleWrites(kind: ArticleKind, regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.contentOf(kind, regionId) });
  const paths = articlePaths(kind);
  const query = { region_id: regionId };
  const item = (id: string) => ({ path: { item_id: id }, query });

  const create = useMutation({
    mutationFn: (body: NoticeIn | FaqIn) =>
      unwrap(api.POST(paths.list, { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: NoticeUpdate | FaqUpdate }) =>
      unwrap(api.PATCH(paths.item, { params: item(id), body })),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE(paths.item, { params: item(id) })),
    onSuccess: refresh,
  });
  return { create, update, remove };
}

/** The address of an item's image, for <img>; `version` (its updated_at) skips stale copies. */
export function orderedImageUrl(kind: OrderedKind, regionId: string, id: string, version: string) {
  const path = `/api/v1/content/${orderedPath(kind)}/${encodeURIComponent(id)}/image`;
  const query = new URLSearchParams({ region_id: regionId, v: version });
  return `${path}?${query.toString()}`;
}

/** One page of banners, spot bubbles or popups, in the rider app's order unless sorted. */
export function useOrderedContent(kind: OrderedKind, regionId: string, params: OrderedListQuery) {
  return useQuery({
    queryKey: queryKeys.contentList(kind, regionId, params),
    queryFn: () =>
      unwrap(
        api.GET(orderedPaths(kind).list, { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** The last Publish of a kind and whether its ON items changed since. */
export function usePublication(kind: OrderedKind, regionId: string) {
  return useQuery({
    queryKey: queryKeys.publication(kind, regionId),
    queryFn: () =>
      unwrap(
        api.GET(orderedPaths(kind).publication, { params: { query: { region_id: regionId } } }),
      ),
  });
}

/**
 * Register, edit, delete, move and publish banners, spot bubbles or popups, and upload or
 * remove their image; each refreshes the kind's lists and its Publish state.
 */
export function useOrderedContentWrites(kind: OrderedKind, regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.contentOf(kind, regionId) });
  const paths = orderedPaths(kind);
  const query = { region_id: regionId };
  const item = (id: string) => ({ path: { item_id: id }, query });

  const create = useMutation({
    mutationFn: (body: HomeContentIn | PopupIn) =>
      unwrap(api.POST(paths.list, { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: HomeContentUpdate | PopupUpdate }) =>
      unwrap(api.PATCH(paths.item, { params: item(id), body })),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE(paths.item, { params: item(id) })),
    onSuccess: refresh,
  });
  const uploadImage = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) =>
      unwrap(
        api.PUT(paths.image, {
          params: item(id),
          // OpenAPI types a file as a string; the request sends the File as form data.
          body: { file: "" },
          bodySerializer: () => {
            const data = new FormData();
            data.append("file", file);
            return data;
          },
        }),
      ),
    onSuccess: refresh,
  });
  const removeImage = useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE(paths.image, { params: item(id) })),
    onSuccess: refresh,
  });
  const move = useMutation({
    mutationFn: ({ id, direction }: { id: string; direction: "up" | "down" }) =>
      unwrap(api.POST(paths.move, { params: item(id), body: { direction } })),
    onSuccess: refresh,
  });
  const publish = useMutation({
    mutationFn: () => unwrap(api.POST(paths.publish, { params: { query } })),
    onSuccess: refresh,
  });
  return { create, update, remove, uploadImage, removeImage, move, publish };
}

/** Kinds whose list has row checkboxes and bulk actions (FR-LIST-08): all but FAQ. */
export type BulkKind = Exclude<ContentKind, "faq">;

const BULK_PATHS: Record<BulkKind, string> = {
  notice: "/api/v1/content/notices/bulk",
  banner: "/api/v1/content/banners/bulk",
  spot_bubble: "/api/v1/content/spot-bubbles/bulk",
  popup: "/api/v1/content/popups/bulk",
};

/** Turn the checked items ON or OFF, or delete them, at once; refreshes the kind's lists. */
export function useContentBulk(kind: BulkKind, regionId: string) {
  const client = useQueryClient();
  // Every kind's bulk path takes the same body, so the notices path stands for all of them.
  const path = BULK_PATHS[kind] as "/api/v1/content/notices/bulk";
  return useMutation({
    mutationFn: (body: BulkIn) =>
      unwrap(api.POST(path, { params: { query: { region_id: regionId } }, body })),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.contentOf(kind, regionId) }),
  });
}

/** One page of app versions (FR-APP-04), newest registration first unless sorted. */
export function useAppVersions(regionId: string, params: AppVersionListQuery) {
  return useQuery({
    queryKey: queryKeys.appVersions(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/app-versions", { params: { query: { ...params, region_id: regionId } } }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** The latest version of each app and platform (its minimum required code is in force). */
export function useCurrentAppVersions(regionId: string) {
  return useQuery({
    queryKey: queryKeys.currentAppVersions(regionId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/app-versions/current", { params: { query: { region_id: regionId } } }),
      ),
  });
}

/** Register an app version (versions are never edited); refreshes the list and the current. */
export function useRegisterAppVersion(regionId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AppVersionIn) =>
      unwrap(
        api.POST("/api/v1/app-versions", { params: { query: { region_id: regionId } }, body }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.appVersionsOf(regionId) }),
  });
}

/** Admin accounts (FR-USER-01), filtered, sorted and paged by the server. */
export function useAccounts(params: AccountListQuery) {
  return useQuery({
    queryKey: queryKeys.accounts(params),
    queryFn: () => unwrap(api.GET("/api/v1/accounts", { params: { query: params } })),
    placeholderData: keepPreviousData,
  });
}

/**
 * Register, edit, activate or deactivate an account and reset its password (FR-USER-02);
 * each refreshes the account lists. Every answer is the stored account.
 */
export function useAccountWrites() {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.accountsAll });
  const path = (id: string) => ({ path: { account_id: id } });

  const create = useMutation({
    mutationFn: (body: AccountIn) => unwrap(api.POST("/api/v1/accounts", { body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: AccountUpdate }) =>
      unwrap(api.PATCH("/api/v1/accounts/{account_id}", { params: path(id), body })),
    onSuccess: refresh,
  });
  const setActive = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      unwrap(
        active
          ? api.POST("/api/v1/accounts/{account_id}/activate", { params: path(id) })
          : api.POST("/api/v1/accounts/{account_id}/deactivate", { params: path(id) }),
      ),
    onSuccess: refresh,
  });
  const resetPassword = useMutation({
    mutationFn: ({ id, password }: { id: string; password: string }) =>
      unwrap(
        api.POST("/api/v1/accounts/{account_id}/reset-password", {
          params: path(id),
          body: { password },
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update, setActive, resetPassword };
}

/** One account's permission grid (FR-USER-03); nothing is loaded while id is undefined. */
export function useAccountPermissions(id: string | undefined) {
  return useQuery({
    queryKey: queryKeys.accountPermissions(id ?? ""),
    queryFn: id
      ? () =>
          unwrap(
            api.GET("/api/v1/accounts/{account_id}/permissions", {
              params: { path: { account_id: id } },
            }),
          )
      : skipToken,
  });
}

/**
 * Save an account's own permission settings (they replace the earlier ones); refreshes the
 * account lists (their Custom mark) and the grids. The answer is the new grid.
 */
export function useSetAccountPermissions() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: PermissionsIn }) =>
      unwrap(
        api.PUT("/api/v1/accounts/{account_id}/permissions", {
          params: { path: { account_id: id } },
          body,
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.accountsAll }),
  });
}

/** One page of service suspensions (GET /suspensions, FR-ADM-02). */
export function useSuspensions(regionId: string, params: SuspensionListQuery) {
  return useQuery({
    queryKey: queryKeys.suspensions(regionId, params),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/suspensions", {
          params: { query: { ...params, region_id: regionId } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** How often the dashboard asks which suspensions are in effect (a time window may start). */
export const SUSPENSIONS_REFRESH_MS = 60_000;

/**
 * The suspensions in effect right now (GET /suspensions/in-effect, FR-ADM-03), refreshed
 * every minute; `enabled` false (no dashboard.view, or no region yet) asks nothing.
 */
export function useSuspensionsInEffect(regionId: string | null) {
  return useQuery({
    queryKey: queryKeys.suspensionsInEffect(regionId ?? ""),
    queryFn: regionId
      ? () =>
          unwrap(
            api.GET("/api/v1/suspensions/in-effect", {
              params: { query: { region_id: regionId } },
            }),
          )
      : skipToken,
    refetchInterval: SUSPENSIONS_REFRESH_MS,
  });
}

/** Register (POST) and edit (PATCH) suspensions; each refreshes the region's suspensions. */
export function useSuspensionWrites(regionId: string) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: queryKeys.suspensionsOf(regionId) });
  const query = { region_id: regionId };
  const create = useMutation({
    mutationFn: (body: SuspensionIn) =>
      unwrap(api.POST("/api/v1/suspensions", { params: { query }, body })),
    onSuccess: refresh,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: SuspensionUpdate }) =>
      unwrap(
        api.PATCH("/api/v1/suspensions/{suspension_id}", {
          params: { path: { suspension_id: id }, query },
          body,
        }),
      ),
    onSuccess: refresh,
  });
  return { create, update };
}
