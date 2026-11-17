// The playback controls under the trip map (FR-OPS-09): play and pause, the speed (1x-16x),
// the playhead as a slider over the window, and the time it stands at (region time).
import { CaretRightOutlined, PauseOutlined } from "@ant-design/icons";
import { Button, Flex, Segmented, Slider, Typography } from "antd";

import { type FormatContext, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { PLAYBACK_SPEEDS, type PlaybackSpeed } from "./replay";
import type { Playback } from "./usePlayback";

/** The slider moves the playhead in whole seconds. */
const STEP_MS = 1000;

interface PlaybackBarProps {
  playback: Playback;
  startMs: number;
  endMs: number;
  ctx: FormatContext;
}

export function PlaybackBar({ playback, startMs, endMs, ctx }: PlaybackBarProps) {
  const { t } = useT();
  const time = (at: number) => formatDateTime(new Date(at), ctx, { style: "timeSeconds" });

  return (
    <Flex gap={12} align="center" wrap>
      {playback.playing ? (
        <Button icon={<PauseOutlined />} onClick={playback.pause}>
          {t("operations:replay.playback.pause")}
        </Button>
      ) : (
        <Button type="primary" icon={<CaretRightOutlined />} onClick={playback.play}>
          {t("operations:replay.playback.play")}
        </Button>
      )}
      <Segmented<PlaybackSpeed>
        aria-label={t("operations:replay.playback.speed")}
        value={playback.speed}
        onChange={playback.setSpeed}
        options={PLAYBACK_SPEEDS.map((speed) => ({
          value: speed,
          label: t("operations:replay.playback.speedValue", { speed }),
        }))}
      />
      <Slider
        style={{ flex: 1, minWidth: 160, margin: "0 8px" }}
        min={startMs}
        max={endMs}
        step={STEP_MS}
        value={playback.at}
        onChange={playback.seek}
        ariaLabelForHandle={t("operations:replay.playback.position")}
        ariaValueTextFormatterForHandle={time}
        tooltip={{ formatter: (value) => (value === undefined ? null : time(value)) }}
      />
      <Typography.Text style={{ fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>
        {time(playback.at)}
      </Typography.Text>
    </Flex>
  );
}
