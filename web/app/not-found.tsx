import Link from "next/link";

export default function NotFound() {
  return (
    <section className="rounded-2xl border border-white/10 bg-white/5 p-6">
      <h1 className="text-2xl font-semibold">Trip not found</h1>
      <p className="mt-3 text-sm text-stone-300">That analysis record is not in the current review folder.</p>
      <Link href="/" className="mt-4 inline-block text-sm text-amber-200 hover:underline">
        All trips
      </Link>
    </section>
  );
}
