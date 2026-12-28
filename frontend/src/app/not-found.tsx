import Link from "next/link";
import { PageHeader } from "@/components/ui/page";

export default function NotFound() {
  return (
    <main className="!max-w-xl">
      <PageHeader title="Page not found" about="The address may be wrong, or the page has moved." />
      <Link href="/" className="btn">
        Go to the dashboard
      </Link>
    </main>
  );
}
