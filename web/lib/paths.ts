const TRIP_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const THUMB_NAME = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}-\d+\.png$/i;

export function isTripId(value: string): boolean {
  return TRIP_ID.test(value);
}

export function isThumbName(value: string): boolean {
  return THUMB_NAME.test(value);
}
