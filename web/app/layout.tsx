import "@fontsource-variable/inter";
import "./globals.css";
import { Providers } from "../components/ui";
export const metadata = {
  title: "StockSense AI | Inventory intelligence",
  description: "Event-aware inventory planning",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
