// Choosing the rider of a call (FR-CS-02): type a passenger ID, nickname or phone number (2
// characters or more) and pick from the matches; contact data stays masked. A rider just
// registered with "New passenger" is passed in as `extra`, so it shows before any search.
import { Select } from "antd";
import { useState } from "react";

import { usePassengerSearch } from "../../api/queries";
import type { Passenger } from "../../api/types";
import { useT } from "../../i18n/useT";

interface PassengerSelectProps {
  regionId: string;
  value?: string;
  onChange?: (value: string | undefined) => void;
  /** Riders to offer whatever the search (e.g. one registered a moment ago). */
  extra?: Passenger[];
  id?: string;
}

function label(passenger: Passenger): string {
  return [passenger.public_id, passenger.nickname, passenger.phone].filter(Boolean).join(" · ");
}

export function PassengerSelect({
  regionId,
  value,
  onChange,
  extra = [],
  id,
}: PassengerSelectProps) {
  const { t } = useT();
  const [text, setText] = useState("");
  const found = usePassengerSearch(regionId, text);
  const [chosen, setChosen] = useState<Passenger | null>(null);

  const riders = new Map<string, Passenger>();
  for (const passenger of [...extra, ...(chosen ? [chosen] : []), ...(found.data?.items ?? [])]) {
    riders.set(passenger.id, passenger);
  }
  return (
    <Select<string>
      id={id}
      showSearch
      allowClear
      value={value}
      filterOption={false}
      onSearch={setText}
      loading={found.isFetching}
      placeholder={t("support:call.passengerSearch")}
      notFoundContent={text.trim().length >= 2 ? t("support:call.passengerNone") : null}
      options={[...riders.values()].map((passenger) => ({
        value: passenger.id,
        label: label(passenger),
      }))}
      onChange={(next) => {
        setChosen(next ? (riders.get(next) ?? null) : null);
        onChange?.(next);
      }}
    />
  );
}
