// Operations > Trip history (map) (FR-OPS-05..09): one vehicle's movements in a time window.
// Filters: date, start time and window length (30 minutes by default) in the region's own
// time, operator (narrows the vehicle list) and vehicle; they live in the URL, so the route
// icon of the Trip history list opens this page on a trip. The map shows the travelled path
// and the stops with their times; beside it the summary (drivers, distance) and the
// timeline, whose entries centre the map on their stop and move the playback there.
// Playback (FR-OPS-09): under the map, play and pause at 1x-16x, a slider over the window,
// and the vehicle moving along its path.
import { SearchOutlined } from "@ant-design/icons";
import { Button, Card, DatePicker, Flex, Form, Select, TimePicker } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import type { Map as LeafletMap } from "leaflet";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";

import { useAllStops, useOperators, useTripReplay, useVehicles } from "../../api/queries";
import type { LiveEvent, Region, Stop, TripReplay } from "../../api/types";
import { MapView } from "../../components/MapView";
import { EmptyState } from "../../components/states/EmptyState";
import { QueryView } from "../../components/states/QueryView";
import { EMPTY_VALUE, type FormatContext, formatContextFor, toRegionTime } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { regionViewport } from "../../map/adapter";
import { FocusLayer, type MapFocus } from "../../map/layers/FocusLayer";
import { PlaybackLayer } from "../../map/layers/PlaybackLayer";
import { ReplayLayer, type ReplayStop } from "../../map/layers/ReplayLayer";
import { useRegion } from "../../region/regionContext";
import { PlaybackBar } from "./PlaybackBar";
import {
  positionAt,
  readReplayFilters,
  REPLAY_WINDOWS,
  type ReplayFilters,
  replayQuery,
  replaySearch,
  stopVisits,
} from "./replay";
import { ReplayPanel } from "./ReplayPanel";
import { usePlayback } from "./usePlayback";

/** Enough for every vehicle of a region (the API's largest page). */
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;
/** Header, page title, filter card, gaps and the playback bar around the map. */
const SPACE_ABOVE = 330;
const PANEL_WIDTH = 360;
/** Zoom used when the map moves to the stop of a timeline entry (street level). */
const STOP_ZOOM = 17;

/** The timeline entry the user picked (its stop gets a ring on the map). */
interface Selection {
  eventId: string;
  stop: Stop;
}

interface FormValues {
  date: Dayjs;
  startTime: Dayjs;
  minutes: number;
  operatorId?: string;
  vehicleId?: string;
}

function formValues(filters: ReplayFilters): FormValues {
  return {
    date: dayjs(filters.date),
    startTime: dayjs(`${filters.date}T${filters.startTime}`),
    minutes: filters.minutes,
    operatorId: filters.operatorId,
    vehicleId: filters.vehicleId,
  };
}

interface ReplayResultProps {
  replay: TripReplay;
  vehicleName: string;
  region: Region;
  ctx: FormatContext;
  stopsById: ReadonlyMap<string, Stop>;
}

/** One replay: the map with the path, its stops and the playing vehicle, the playback bar
 *  under it and the side panel. Selecting a timeline entry centres the map on its stop and
 *  moves the playback to its time. */
function ReplayResult({ replay, vehicleName, region, ctx, stopsById }: ReplayResultProps) {
  const { t, i18n } = useT();
  const [map, setMap] = useState<LeafletMap | null>(null);
  const [selected, setSelected] = useState<Selection | null>(null);
  const startMs = Date.parse(replay.start);
  const endMs = Date.parse(replay.end);
  const playback = usePlayback(startMs, endMs);
  const { seek } = playback;
  const vehicleAt = positionAt(replay.path, playback.at);

  const stopName = useCallback(
    (stop: Stop) => localizedText(stop.name, i18n.language, region.default_locale),
    [i18n.language, region.default_locale],
  );

  const select = useCallback(
    (event: LiveEvent) => {
      const stop = event.stop_id ? stopsById.get(event.stop_id) : undefined;
      if (!stop) {
        return;
      }
      map?.setView([stop.lat, stop.lng], Math.max(map.getZoom(), STOP_ZOOM));
      setSelected({ eventId: event.id, stop });
      seek(Date.parse(event.ts));
    },
    [map, stopsById, seek],
  );

  const focus: MapFocus | null = selected
    ? {
        position: [selected.stop.lat, selected.stop.lng],
        label: `${selected.stop.code} · ${stopName(selected.stop)}`,
      }
    : null;

  const replayStops: ReplayStop[] = stopVisits(replay.events, stopsById).map(({ stop, ts }) => ({
    id: stop.id,
    position: [stop.lat, stop.lng],
    time: toRegionTime(ts, region.timezone),
    label: `${stopName(stop)} (${stop.code})`,
  }));

  return (
    <Flex gap={12} style={{ height: `calc(100vh - ${SPACE_ABOVE}px)`, minHeight: 440 }}>
      <Flex vertical gap={8} style={{ flex: 1, minWidth: 0 }}>
        <div style={{ flex: 1, minHeight: 0 }}>
          <MapView
            viewport={regionViewport(region)}
            label={t("operations:replay.mapLabel")}
            onMap={setMap}
          >
            <ReplayLayer
              path={replay.path}
              stops={replayStops}
              fitKey={`${replay.vehicle_id}:${replay.start}:${replay.end}`}
            />
            <FocusLayer focus={focus} />
            {vehicleAt && (
              <PlaybackLayer
                name={vehicleName}
                position={vehicleAt.position}
                headingDeg={vehicleAt.headingDeg}
                follow={playback.playing}
              />
            )}
          </MapView>
        </div>
        <PlaybackBar playback={playback} startMs={startMs} endMs={endMs} ctx={ctx} />
      </Flex>
      <div style={{ width: PANEL_WIDTH, flexShrink: 0, display: "flex", minHeight: 0 }}>
        <ReplayPanel
          replay={replay}
          vehicleName={vehicleName}
          region={region}
          ctx={ctx}
          stopsById={stopsById}
          selectedEventId={selected?.eventId ?? null}
          onSelect={select}
        />
      </div>
    </Flex>
  );
}

function TripReplayView({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const [params, setParams] = useSearchParams();
  const filters = useMemo(
    () => readReplayFilters(params, region.timezone),
    [params, region.timezone],
  );
  const replay = useTripReplay(region.id, replayQuery(filters));
  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const stops = useAllStops(region.id);
  const [form] = Form.useForm<FormValues>();
  // Each replay (vehicle and window) starts with its own map, selection and playback.
  const replayKey = replaySearch(filters).toString();

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const stopsById = useMemo(
    () => new Map<string, Stop>((stops.data ?? []).map((stop) => [stop.id, stop])),
    [stops.data],
  );
  const vehicleList = vehicles.data?.items ?? [];
  const operatorId = Form.useWatch("operatorId", form);
  const vehicleOptions = vehicleList
    .filter((vehicle) => !operatorId || vehicle.operator_id === operatorId)
    .map((vehicle) => ({ value: vehicle.id, label: vehicle.display_name }));
  const vehicleName =
    vehicleList.find((vehicle) => vehicle.id === filters.vehicleId)?.display_name ?? EMPTY_VALUE;

  // Show the applied filters whenever the URL changes (Show, a link, Back/Forward).
  useEffect(() => {
    form.setFieldsValue(formValues(filters));
  }, [form, filters]);

  const show = (values: FormValues) =>
    setParams(
      replaySearch({
        operatorId: values.operatorId,
        vehicleId: values.vehicleId,
        date: values.date.format("YYYY-MM-DD"),
        startTime: values.startTime.format("HH:mm"),
        minutes: values.minutes,
      }),
    );

  const content = !filters.vehicleId ? (
    <EmptyState description={t("operations:replay.chooseVehicle")} />
  ) : (
    <QueryView query={replay} isEmpty={() => false}>
      {(data) =>
        data.trips.length === 0 && data.events.length === 0 ? (
          <EmptyState description={t("operations:replay.empty", { vehicle: vehicleName })} />
        ) : (
          <ReplayResult
            key={replayKey}
            replay={data}
            vehicleName={vehicleName}
            region={region}
            ctx={ctx}
            stopsById={stopsById}
          />
        )
      }
    </QueryView>
  );

  return (
    <Flex vertical gap={16}>
      <Card size="small">
        <Form<FormValues>
          form={form}
          layout="inline"
          initialValues={formValues(filters)}
          onFinish={show}
          style={{ rowGap: 12 }}
        >
          <Form.Item name="date" label={t("operations:replay.field.date")}>
            <DatePicker
              allowClear={false}
              format="YYYY-MM-DD"
              aria-label={t("operations:replay.field.date")}
            />
          </Form.Item>
          <Form.Item name="startTime" label={t("operations:replay.field.startTime")}>
            <TimePicker
              allowClear={false}
              format="HH:mm"
              minuteStep={5}
              needConfirm={false}
              aria-label={t("operations:replay.field.startTime")}
            />
          </Form.Item>
          <Form.Item name="minutes" label={t("operations:replay.field.window")}>
            <Select
              style={{ width: 130 }}
              aria-label={t("operations:replay.field.window")}
              options={REPLAY_WINDOWS.map((count) => ({
                value: count,
                label: t("operations:replay.minutes", { count }),
              }))}
            />
          </Form.Item>
          <Form.Item name="operatorId" label={t("operations:replay.field.operator")}>
            <Select
              allowClear
              placeholder={t("list:filter.any")}
              style={{ width: 200 }}
              aria-label={t("operations:replay.field.operator")}
              options={(operators.data?.items ?? []).map((operator) => ({
                value: operator.id,
                label: operator.name,
              }))}
              // A vehicle of another operator would no longer be in the list.
              onChange={() => form.setFieldValue("vehicleId", undefined)}
            />
          </Form.Item>
          <Form.Item
            name="vehicleId"
            label={t("operations:replay.field.vehicle")}
            rules={[{ required: true, message: t("errors:field.missing") }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              style={{ width: 140 }}
              aria-label={t("operations:replay.field.vehicle")}
              options={vehicleOptions}
            />
          </Form.Item>
          <Form.Item style={{ marginInlineEnd: 0 }}>
            <Button type="primary" htmlType="submit" icon={<SearchOutlined />}>
              {t("operations:replay.show")}
            </Button>
          </Form.Item>
        </Form>
      </Card>
      <Card size="small">{content}</Card>
    </Flex>
  );
}

export function TripReplayPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <TripReplayView key={region.id} region={region} />;
}
