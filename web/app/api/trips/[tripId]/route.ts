import { loadTrip } from "@/lib/source";

export async function GET(
  _request: Request,
  context: { params: Promise<{ tripId: string }> },
) {
  const { tripId } = await context.params;
  const trip = await loadTrip(tripId);
  if (!trip) {
    return Response.json({ error: "trip not found" }, { status: 404 });
  }
  return Response.json(trip);
}
