import { privateMetadata } from "@/lib/site";

export const metadata = privateMetadata("Mi historial");

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
