"""Rider inquiries (FR-CS-04): the questions riders send through the app.

The simulation lets riders write a few a day (INQUIRIES_PER_DAY, arriving as a Poisson
process at any hour), so the Inquiries page and the passenger detail have data. The texts are
invented templates in the region's language (Korean or English; no real messages, NFR-PRIV-01).
Questions about a ride (payment, lost item, driver) come from a rider who recently completed
one and mention its vehicle, drop-off stop and time; the others come from any rider.
Titles and bodies are rider-written data, not interface text, so they are not translated.
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from simulator.kinds import InquiryType

INQUIRIES_PER_DAY = 3.0
TYPE_WEIGHTS: tuple[tuple[InquiryType, int], ...] = (
    (InquiryType.USAGE, 30),
    (InquiryType.PAYMENT, 20),
    (InquiryType.LOST_ITEM, 20),
    (InquiryType.DRIVER, 15),
    (InquiryType.OTHER, 15),
)
ABOUT_A_RIDE = frozenset({InquiryType.PAYMENT, InquiryType.LOST_ITEM, InquiryType.DRIVER})

# (title, body) per language and type. {vehicle}, {stop}, {time} and {item} are filled in.
TEMPLATES: dict[str, dict[InquiryType, tuple[tuple[str, str], ...]]] = {
    "ko": {
        InquiryType.LOST_ITEM: (
            (
                "물건을 두고 내렸어요",
                "{time}쯤 {vehicle} 차량을 타고 {stop} 정류장에서 내렸는데 {item}을(를) 두고 "
                "내린 것 같습니다. 찾을 수 있을까요?",
            ),
            (
                "분실물 문의",
                "{vehicle} 차량 뒷좌석에 {item}을(를) 놓고 내렸습니다. {stop}에서 {time}쯤 "
                "하차했어요. 연락 부탁드립니다.",
            ),
        ),
        InquiryType.DRIVER: (
            (
                "기사님 칭찬합니다",
                "{time}쯤 {vehicle} 차량 기사님이 짐을 들어 주시고 친절하게 안내해 주셨어요. "
                "감사 인사 전해 주세요.",
            ),
            (
                "운전이 조금 급했어요",
                "{stop} 정류장으로 가는 {vehicle} 차량이 급정거를 여러 번 했습니다. "
                "안전 운전 부탁드립니다.",
            ),
        ),
        InquiryType.PAYMENT: (
            (
                "결제가 두 번 된 것 같아요",
                "{time}쯤 {stop}까지 이용했는데 카드 결제 알림이 두 번 왔습니다. "
                "확인 후 한 건 취소 부탁드립니다.",
            ),
            (
                "요금이 예상보다 많이 나왔어요",
                "{vehicle} 차량으로 {stop}까지 갔는데 앱에서 본 예상 요금보다 많이 "
                "결제되었습니다. 확인 부탁드립니다.",
            ),
        ),
        InquiryType.USAGE: (
            ("예약은 언제까지 할 수 있나요?", "출발 몇 분 전까지 예약할 수 있는지 궁금합니다."),
            (
                "휠체어로 탈 수 있나요?",
                "휠체어를 이용하는데 탑승 가능한 차량이 있는지 알고 싶어요.",
            ),
            (
                "정류장을 찾기 어려워요",
                "앱에 표시된 정류장 위치가 실제와 조금 다른 것 같아요. 안내 표지가 있으면 "
                "좋겠습니다.",
            ),
            ("여러 명이 함께 탈 수 있나요?", "가족 세 명이 함께 타려면 어떻게 호출하면 되나요?"),
        ),
        InquiryType.OTHER: (
            (
                "정류장을 추가해 주세요",
                "집 근처에 정류장이 없어서 불편합니다. 새 정류장을 검토해 주세요.",
            ),
            ("앱 알림이 오지 않아요", "차량 도착 알림이 오지 않습니다. 설정은 켜 두었어요."),
            ("운행 시간이 궁금해요", "주말에도 밤 10시까지 운행하나요?"),
        ),
    },
    "en": {
        InquiryType.LOST_ITEM: (
            (
                "I left something in the vehicle",
                "I got off {vehicle} at {stop} around {time} and think I left my {item} "
                "behind. Can you help me get it back?",
            ),
            (
                "Lost item",
                "My {item} is still on the back seat of {vehicle}. I got off at {stop} "
                "around {time}. Please contact me.",
            ),
        ),
        InquiryType.DRIVER: (
            (
                "Thanks to the driver",
                "The driver of {vehicle} helped me with my bags around {time} and was very "
                "kind. Please pass on my thanks.",
            ),
            (
                "Driving felt rushed",
                "{vehicle} braked hard several times on the way to {stop}. Please ask the "
                "driver to drive more gently.",
            ),
        ),
        InquiryType.PAYMENT: (
            (
                "Charged twice",
                "I rode to {stop} around {time} and my card was charged twice. Please refund "
                "one of the payments.",
            ),
            (
                "Fare higher than expected",
                "I rode {vehicle} to {stop} and paid more than the estimate the app showed. "
                "Could you check?",
            ),
        ),
        InquiryType.USAGE: (
            (
                "How early must I book?",
                "How many minutes before the ride can I still make a reservation?",
            ),
            (
                "Can I ride with a wheelchair?",
                "I use a wheelchair. Are there vehicles I can board?",
            ),
            (
                "Hard to find the stop",
                "The stop on the map seems a little off from where it really is. A sign would "
                "help.",
            ),
            ("Can several people ride together?", "How do I book a ride for three people?"),
        ),
        InquiryType.OTHER: (
            ("Please add a stop", "There is no stop near my home. Please consider adding one."),
            ("No arrival notifications", "I get no notification when the vehicle arrives."),
            ("Service hours", "Does the service run until 10 pm at weekends too?"),
        ),
    },
}
ITEMS = {
    "ko": ("우산", "지갑", "휴대폰 충전기", "장바구니", "모자", "책"),
    "en": ("umbrella", "wallet", "phone charger", "shopping bag", "hat", "book"),
}


@dataclass(frozen=True)
class RecentRide:
    """A completed ride a rider might write about."""

    passenger_id: str
    vehicle_name: str
    stop_code: str
    dropped_off_at: datetime


@dataclass(frozen=True)
class InquiryDraft:
    passenger_id: str
    type: InquiryType
    title: str
    body: str


class InquiryModel:
    """Draws when the next inquiry arrives and writes it, from its own random stream."""

    def __init__(
        self,
        rng: random.Random,
        locale: str,
        timezone: str,
        per_day: float = INQUIRIES_PER_DAY,
    ) -> None:
        self._rng = rng
        self._templates = TEMPLATES.get(locale, TEMPLATES["en"])
        self._items = ITEMS.get(locale, ITEMS["en"])
        self._zone = ZoneInfo(timezone)
        self._per_day = per_day

    def next_arrival(self, after: datetime) -> datetime:
        return after + timedelta(seconds=self._rng.expovariate(self._per_day / 86_400))

    def write(
        self, rides: Sequence[RecentRide], passenger_ids: Sequence[str]
    ) -> InquiryDraft | None:
        """One inquiry: its type, the rider and the text (None: there is no rider at all)."""
        kind = self._rng.choices(
            [kind for kind, _ in TYPE_WEIGHTS], weights=[weight for _, weight in TYPE_WEIGHTS]
        )[0]
        ride = self._rng.choice(rides) if rides else None
        if kind in ABOUT_A_RIDE and ride is None:
            kind = InquiryType.USAGE  # nobody has ridden yet: a general question instead
        if kind in ABOUT_A_RIDE and ride is not None:
            passenger_id = ride.passenger_id
        elif passenger_ids:
            passenger_id = self._rng.choice(passenger_ids)
        else:
            return None
        title, body = self._rng.choice(self._templates[kind])
        values = {
            "vehicle": ride.vehicle_name if ride else "",
            "stop": ride.stop_code if ride else "",
            "time": ride.dropped_off_at.astimezone(self._zone).strftime("%H:%M") if ride else "",
            "item": self._rng.choice(self._items),
        }
        return InquiryDraft(passenger_id, kind, title, body.format(**values))
