// One Appendix A page inside the shell: checks the page's permission (FR-SHELL-06), then shows
// its breadcrumbs and title and its content. Pages that are built are listed in BUILT_PAGES;
// every other page shows a placeholder until its phase adds it here.
import type { ComponentType } from "react";

import { useCurrentUser } from "../auth/authContext";
import { AccountsPage } from "../pages/accounts/AccountsPage";
import { ScheduledChangesPage } from "../pages/admin/ScheduledChangesPage";
import { SuspensionsPage } from "../pages/admin/SuspensionsPage";
import { AppVersionsPage } from "../pages/content/AppVersionsPage";
import { FaqPage } from "../pages/content/FaqPage";
import { HomeContentPage } from "../pages/content/HomeContentPage";
import { NoticesPage } from "../pages/content/NoticesPage";
import { PopupsPage } from "../pages/content/PopupsPage";
import { DashboardPage } from "../pages/dashboard/DashboardPage";
import { ForbiddenPage } from "../pages/errors/StatusPages";
import { DriversPage } from "../pages/fleet/DriversPage";
import { OperatorsPage } from "../pages/fleet/OperatorsPage";
import { VehiclesPage } from "../pages/fleet/VehiclesPage";
import { ServiceAreasPage } from "../pages/map/ServiceAreasPage";
import { StopsPage } from "../pages/map/StopsPage";
import { OperatingRulesPage } from "../pages/operations/OperatingRulesPage";
import { SchedulePage } from "../pages/operations/SchedulePage";
import { TripHistoryPage } from "../pages/operations/TripHistoryPage";
import { TripReplayPage } from "../pages/operations/TripReplayPage";
import { PassengersPage } from "../pages/passengers/PassengersPage";
import { PlaceholderPage } from "../pages/placeholder/PlaceholderPage";
import { StatisticsPage } from "../pages/statistics/StatisticsPage";
import { CallsPage } from "../pages/support/CallsPage";
import { InquiriesPage } from "../pages/support/InquiriesPage";
import { PageHeader } from "./layout/PageHeader";
import type { PageEntry, PageKey } from "./navigation";

const BUILT_PAGES: Partial<Record<PageKey, ComponentType>> = {
  dashboard: DashboardPage,
  schedule: SchedulePage,
  operators: OperatorsPage,
  vehicles: VehiclesPage,
  drivers: DriversPage,
  tripHistoryMap: TripReplayPage,
  tripHistory: TripHistoryPage,
  operatingRules: OperatingRulesPage,
  serviceAreas: ServiceAreasPage,
  stops: StopsPage,
  calls: CallsPage,
  inquiries: InquiriesPage,
  passengers: PassengersPage,
  homeContent: HomeContentPage,
  notices: NoticesPage,
  popups: PopupsPage,
  faq: FaqPage,
  appVersions: AppVersionsPage,
  statistics: StatisticsPage,
  adminAccounts: AccountsPage,
  scheduledChanges: ScheduledChangesPage,
  serviceSuspensions: SuspensionsPage,
};

export function PageRoute({ page }: { page: PageEntry }) {
  const user = useCurrentUser();

  if (!user.permissions.includes(page.module.permission)) {
    return <ForbiddenPage />;
  }
  const Page = BUILT_PAGES[page.key];
  return (
    <>
      <PageHeader page={page} />
      {Page ? <Page /> : <PlaceholderPage milestone={page.milestone} />}
    </>
  );
}
