import { privateMetadata, sectionTitle } from "@/lib/site";

export const metadata = { ...privateMetadata("Mis herramientas"), title: sectionTitle("Mis herramientas") };

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
