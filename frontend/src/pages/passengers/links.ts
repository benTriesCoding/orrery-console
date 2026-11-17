// Links to a passenger from other pages (FR-OPS-13): the Passengers list searched by the
// public ID, with that passenger's drawer opened.
export const OPEN_PARAM = "open";

export function passengerLink(publicId: string): string {
  const params = new URLSearchParams({ q: publicId, q_field: "public_id", [OPEN_PARAM]: publicId });
  return `/passengers?${params.toString()}`;
}
