"use client";

/**
 * Admin: métricas internas del motor de deportes (bloque F de las correcciones del
 * cliente). El cliente no ve nada de esto, y aquí "ganadas" y "perdidas" se llaman así.
 */

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { EngineTabs } from "@/components/admin/EngineTabs";
import { SportsPerformance } from "@/components/admin/SportsPerformance";
import { RecommendationsPanel } from "@/components/admin/SportsRecommendations";
import { PageSkeleton } from "@/components/PageSkeleton";
import { useSession } from "@/lib/session";

export default function AdminSportsEnginePage() {
  const { user, loading } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (user.role !== "admin") router.replace("/dashboard");
  }, [loading, user, router]);

  if (loading || !user || user.role !== "admin") return <PageSkeleton shape="list" />;

  return (
    <main className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:p-6">
      <header>
        <h1 className="font-display text-3xl font-semibold leading-none">Motor</h1>
        <p className="mt-1 text-sm text-muted">
          Cómo le ha ido al motor de deportes con lo que ya terminó. Métricas internas que el cliente
          no ve.
        </p>
        <EngineTabs />
      </header>
      <SportsPerformance />
      <RecommendationsPanel />
    </main>
  );
}
