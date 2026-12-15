import Link from "next/link";
export default function Denied() {
  return (
    <main className="content">
      <h1>Access denied</h1>
      <p>Your account doesn’t have access to this workspace.</p>
      <Link href="/">Return to your portal</Link>
    </main>
  );
}
