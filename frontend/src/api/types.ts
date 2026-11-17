// Short names for the generated schema types the UI uses most.
import type { components, operations } from "./schema";

export type Schemas = components["schemas"];

export type MetaConfig = Schemas["MetaConfig"];
export type AuthSession = Schemas["AuthSession"];
export type Me = Schemas["Me"];
export type Role = Schemas["Role"];
export type Region = Schemas["Region"];
export type PreferencesIn = Schemas["PreferencesIn"];
/** Changing your own password (FR-USER-02); the answer is the updated AuthSession. */
export type PasswordChangeIn = Schemas["PasswordChangeIn"];
/** The pages a user starred in the sidebar (FR-SHELL-02). */
export type Favorites = Schemas["Favorites"];

// Live dashboard (Phase 4): the snapshot, the WebSocket messages and what they carry.
export type Vehicle = Schemas["Vehicle"];
export type VehicleLiveState = Schemas["VehicleLiveState"];
export type LiveDriver = Schemas["LiveDriver"];
export type Call = Schemas["Call"];
export type CallStatus = Schemas["CallStatus"];
/** An operational event (named LiveEvent: "Event" is already the browser's DOM event type). */
export type LiveEvent = Schemas["Event"];
export type KpiSet = Schemas["KpiSet"];
/** A named KPI period in the region's calendar: today, week or month (GET /stats/kpis). */
export type PeriodName = Schemas["PeriodName"];
/** A KPI period as region-local dates "YYYY-MM-DD", both included (the Statistics page). */
export type KpiRange = { date_from: string; date_to: string };
/** The Statistics page's period plus, optionally, one operator's fleet (FR-STAT-05). */
export type StatsFilter = KpiRange & { operator_id?: string };
/** The Statistics charts (FR-STAT-04): outcomes, pooling, hours and days. */
export type StatsCharts = Schemas["StatsCharts"];
export type CallOutcome = Schemas["CallOutcome"];
export type LiveSnapshot = Schemas["LiveSnapshot"];
export type LiveMessage = Schemas["LiveMessage"];
export type LiveStatus = Schemas["LiveStatus"];
export type Stop = Schemas["Stop"];
/** A new stop (POST /stops) and an edit or move of one (PATCH sends only what changed). */
export type StopIn = Schemas["StopIn"];
export type StopUpdate = Schemas["StopUpdate"];
export type StopCallType = Schemas["StopCallType"];
export type StopCategory = Schemas["StopCategory"];
export type StopStatus = Schemas["StopStatus"];
export type AreaKind = Schemas["AreaKind"];
/** GeoJSON polygon coordinates ([lng, lat] positions) as the client hands them over: plain
 * number arrays (the generated schema's position tuples are not kept). */
export type AreaGeometry =
  | { type: "Polygon"; coordinates: number[][][] }
  | { type: "MultiPolygon"; coordinates: number[][][][] };
/** A service area (FR-MAP-01) and an edit of one (PATCH sends only the changed fields). */
export type ServiceArea = Omit<Schemas["ServiceArea"], "geometry"> & { geometry: AreaGeometry };
export type ServiceAreaUpdate = Omit<Schemas["ServiceAreaUpdate"], "geometry"> & {
  geometry?: AreaGeometry;
};
/** A new area (POST /service-areas, FR-MAP-03). */
export type ServiceAreaIn = Omit<Schemas["ServiceAreaIn"], "geometry"> & { geometry: AreaGeometry };
/** What a GeoJSON import does with one area, and with the whole file (FR-MAP-03). */
export type AreaImportItem = Omit<Schemas["AreaImportItem"], "area"> & { area: ServiceAreaIn };
export type AreaImportResult = Omit<Schemas["AreaImportResult"], "items"> & {
  items: AreaImportItem[];
};

// Fleet and trip history (Phase 5); operator and driver writes, trip replay (Phase 6).
export type Operator = Schemas["Operator"];
export type OperatorDetails = Schemas["OperatorDetails"];
export type OperatorUpdate = Schemas["OperatorUpdate"];
export type Driver = Schemas["Driver"];
export type DriverIn = Schemas["DriverIn"];
export type DriverUpdate = Schemas["DriverUpdate"];
export type VehicleIn = Schemas["VehicleIn"];
export type VehicleUpdate = Schemas["VehicleUpdate"];
export type VehicleStatus = Schemas["VehicleStatus"];
export type FuelType = Schemas["FuelType"];
export type FuelEfficiencyUnit = Schemas["FuelEfficiencyUnit"];
export type Trip = Schemas["Trip"];
export type TripReplay = Schemas["TripReplay"];
/** Schedules (FR-OPS-01..03): an operator's versions, and one in effect with its weekly blocks. */
export type ScheduleVersion = Schemas["ScheduleVersion"];
export type Schedule = Schemas["Schedule"];
export type ScheduleBlock = Schemas["ScheduleBlock"];
export type ScheduleBlockKind = Schemas["ScheduleBlockKind"];
export type TimedPoint = Schemas["TimedPoint"];
/** Operating rules (FR-OPS-15): one operator's row of the page, and the body of a save. */
export type OperatorRules = Schemas["OperatorRules"];
export type OperatingRulesIn = Schemas["OperatingRulesIn"];
/** Passengers (FR-PAX-01..03): contact data arrives masked; a reveal returns it in full. */
export type Passenger = Schemas["Passenger"];
export type PassengerContact = Schemas["PassengerContact"];
export type SignupType = Schemas["SignupType"];
export type BookingType = Schemas["BookingType"];
export type CallChannel = Schemas["CallChannel"];
export type PassengerListQuery = NonNullable<operations["list_passengers"]["parameters"]["query"]>;
export type PassengerIn = Schemas["PassengerIn"];
/** Calls registered and cancelled by staff (FR-CS-01..03). */
export type CallIn = Schemas["CallIn"];
export type CallEstimate = Schemas["CallEstimate"];
export type CallCancelIn = Schemas["CallCancelIn"];
export type CancelReason = Schemas["CancelReason"];
export type CallListQuery = NonNullable<operations["list_calls"]["parameters"]["query"]>;
/** Riders' inquiries and staff's answers (FR-CS-04). */
export type Inquiry = Schemas["Inquiry"];
export type InquiryType = Schemas["InquiryType"];
export type InquiryStatus = Schemas["InquiryStatus"];
export type InquiryListQuery = NonNullable<operations["list_inquiries"]["parameters"]["query"]>;
/** Rider-app content (FR-APP-01..05): one item of any kind, its ON/OFF status, notices. */
export type ContentItem = Schemas["ContentItem"];
export type ContentStatus = Schemas["ContentStatus"];
export type NoticeIn = Schemas["NoticeIn"];
export type NoticeUpdate = Schemas["NoticeUpdate"];
export type NoticeListQuery = NonNullable<operations["list_notices"]["parameters"]["query"]>;
/** Home content (FR-APP-01): top banners and spot bubbles share their bodies. */
export type HomeContentIn = Schemas["HomeContentIn"];
export type HomeContentUpdate = Schemas["HomeContentUpdate"];
/** Popups (FR-APP-02): as home content plus a type, and a body for text popups. */
export type PopupIn = Schemas["PopupIn"];
export type PopupUpdate = Schemas["PopupUpdate"];
export type PopupType = Schemas["PopupType"];
/** One action on the checked items of a list (FR-LIST-08), and what it did. */
export type BulkIn = Schemas["BulkIn"];
export type BulkResult = Schemas["BulkResult"];
export type BulkAction = BulkIn["action"];
/** FAQ (FR-APP-05): a question and its answer in a category. */
export type FaqIn = Schemas["FaqIn"];
export type FaqUpdate = Schemas["FaqUpdate"];
/** The list query of banners, spot bubbles and popups (the same for all three). */
export type OrderedListQuery = NonNullable<operations["list_banners"]["parameters"]["query"]>;
/** App versions (FR-APP-04): registered, never edited. */
export type AppVersion = Schemas["AppVersion"];
export type AppVersionIn = Schemas["AppVersionIn"];
export type AppKind = Schemas["AppKind"];
export type AppPlatform = Schemas["AppPlatform"];
export type AppVersionListQuery = NonNullable<
  operations["list_app_versions"]["parameters"]["query"]
>;
/** The list query of notices and FAQ (FAQ also take a category). */
export type ArticleListQuery = NonNullable<operations["list_faqs"]["parameters"]["query"]>;
/** Publish (FR-APP-01): the last one of a kind, and whether anything changed since. */
export type ContentPublication = Schemas["ContentPublication"];
export type PublicationState = Schemas["PublicationState"];
/** Admin accounts (FR-USER-01/02): console users, not region-scoped. */
export type AdminAccount = Schemas["AdminAccount"];
export type AccountIn = Schemas["AccountIn"];
export type AccountUpdate = Schemas["AccountUpdate"];
export type AccountListQuery = NonNullable<
  operations["list_admin_accounts"]["parameters"]["query"]
>;
/** The permission editor (FR-USER-03): one account's module x action grid. */
export type AccountPermissions = Schemas["AccountPermissions"];
export type ModulePermissions = Schemas["ModulePermissions"];
export type PermissionsIn = Schemas["PermissionsIn"];
export type PermissionAction = Schemas["PermissionAction"];
export type PermissionModule = Schemas["PermissionModule"];
export type VehiclePage = Schemas["Page_Vehicle_"];
export type TripPage = Schemas["Page_Trip_"];
export type OperatorPage = Schemas["Page_Operator_"];
export type DriverPage = Schemas["Page_Driver_"];
/** Query parameters of the list endpoints (filters, paging, sort, search, dates). */
export type OperatorListQuery = NonNullable<operations["list_operators"]["parameters"]["query"]>;
export type DriverListQuery = NonNullable<operations["list_drivers"]["parameters"]["query"]>;
export type VehicleListQuery = NonNullable<operations["list_vehicles"]["parameters"]["query"]>;
export type TripListQuery = NonNullable<operations["list_trips"]["parameters"]["query"]>;
export type StopListQuery = NonNullable<operations["list_stops"]["parameters"]["query"]>;
export type ServiceAreaListQuery = NonNullable<
  operations["list_service_areas"]["parameters"]["query"]
>;
export type TripReplayQuery = Omit<operations["trip_replay"]["parameters"]["query"], "region_id">;

// Schedule upload and scheduled changes (Phase 11.4-11.5, FR-OPS-04, FR-ADM-01).
export type SchedulePreview = Schemas["SchedulePreview"];
export type SchedulePreviewBlock = Schemas["SchedulePreviewBlock"];
export type ScheduledChange = Schemas["ScheduledChange"];
/** One change with what it holds: a schedule's blocks, or a service-area file's areas. */
export type ScheduledChangeDetail = Omit<Schemas["ScheduledChangeDetail"], "areas"> & {
  areas?: AreaImportItem[] | null;
};
export type ScheduledChangeListQuery = NonNullable<
  operations["list_scheduled_changes"]["parameters"]["query"]
>;
export type ScheduledChangeType = Schemas["ScheduledChangeType"];
export type ScheduledChangeStatus = Schemas["ScheduledChangeStatus"];

// Service suspensions (Phase 11.6, FR-ADM-02/03).
export type ServiceSuspension = Schemas["ServiceSuspension"];
export type SuspensionIn = Schemas["SuspensionIn"];
export type SuspensionUpdate = Schemas["SuspensionUpdate"];
export type SuspensionListQuery = NonNullable<
  operations["list_suspensions"]["parameters"]["query"]
>;
export type SuspensionScopeType = Schemas["SuspensionScopeType"];
export type SuspensionInactiveType = Schemas["SuspensionInactiveType"];
export type SuspensionStatus = Schemas["SuspensionStatus"];
