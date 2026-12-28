import { loadThumb } from "@/lib/source";

export async function GET(
  _request: Request,
  context: { params: Promise<{ tripId: string; name: string }> },
) {
  const { tripId, name } = await context.params;
  const thumb = await loadThumb(tripId, name);
  if (!thumb) {
    return new Response("Not found", { status: 404 });
  }
  return new Response(new Uint8Array(thumb), {
    headers: {
      "Content-Type": "image/png",
      "Cache-Control": "private, max-age=60",
    },
  });
}
