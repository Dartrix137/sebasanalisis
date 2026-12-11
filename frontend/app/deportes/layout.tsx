import { privateMetadata, sectionTitle } from "@/lib/site";

export const metadata = { ...privateMetadata("Deportes"), title: sectionTitle("Deportes") };

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
