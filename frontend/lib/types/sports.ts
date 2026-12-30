import type { components } from "../api/schema";

type S = components["schemas"];

export type SportsEventItem = S["SportsEventItem"];
export type SportsEventListItem = S["SportsEventListItem"];
export type SportsPreliminaryItem = S["SportsPreliminaryItem"];
export type SportsEventListResponse = S["SportsEventListResponse"];
export type SportsCatalogResponse = S["SportsCatalogResponse"];

/** Los filtros de `GET /sports/events`. */
export interface SportsEventFilters {
  sport: SportsEventItem["sport"];
  modality?: "live";
  /** Un día de Bogotá; sin él y sin `all_days`, hoy. */
  date?: string | null;
  all_days?: boolean;
  competition?: string | null;
  tournament?: string | null;
  team?: string | null;
}
export type SportsPlayerItem = S["SportsPlayerItem"];
export type SportsEventPlayersResponse = S["SportsEventPlayersResponse"];
export type SportsEvaluationItem = S["SportsEvaluationItem"];
export type SportsLiveStatus = S["SportsLiveStatus"];
export type SportsAnalysisResponse = S["SportsAnalysisResponse"];
export type SportsLiveBestResponse = S["SportsLiveBestResponse"];
export type SportsModalityItem = S["SportsModalityItem"];
export type SportsModalitiesResponse = S["SportsModalitiesResponse"];
export type SportsDailyRecommendation = S["SportsDailyRecommendation"];
export type SportsDailyResponse = S["SportsDailyResponse"];
export type SportsDailyOverallResponse = S["SportsDailyOverallResponse"];
export type SportsAverages = S["SportsAverages"];
export type SportsTeamFacts = S["SportsTeamFacts"];
export type SportsPlayerFacts = S["SportsPlayerFacts"];
export type SportsFactsResponse = S["SportsFactsResponse"];
export type SportsEvaluateRequest = S["SportsEvaluateRequest"];
export type SportsEvaluationResponse = S["SportsEvaluationResponse"];

// Gestion de capital y registro de apuestas (tarea 9). El capital entra y sale
// con el mismo modelo; FastAPI lo publica dos veces (-Input/-Output).
export type SportsBankrollSettings = S["SportsBankrollSettings"];
export type SportsBankrollUpdate = S["SportsBankrollUpdate"];
export type SportsMovementCreate = S["SportsMovementCreate"];
export type SportsStageCreate = S["SportsStageCreate"];
export type SportsBankrollState = S["SportsBankrollState"];
export type SportsBankrollResponse = S["SportsBankrollResponse"];
export type SportsBetCreate = S["SportsBetCreate"];
export type SportsBetCorrection = S["SportsBetCorrection"];
export type SportsBetItem = S["SportsBetItem"];
export type SportsBetListResponse = S["SportsBetListResponse"];
export type SportsBetTotals = S["SportsBetTotals"];
export type SportsMarketTotals = S["SportsMarketTotals"];
export type SportsStatsResponse = S["SportsStatsResponse"];
export type SportsBetCorrectionEntry = S["SportsBetCorrectionEntry"];

// Combinadas.
export type SportsParlayEvaluateRequest = S["SportsParlayEvaluateRequest"];
export type SportsParlayEvaluationResponse = S["SportsParlayEvaluationResponse"];
export type SportsParlayLegEvaluation = S["SportsParlayLegEvaluation"];
export type SportsParlayCreate = S["SportsParlayCreate"];
export type SportsParlayCorrection = S["SportsParlayCorrection"];
export type SportsParlayItem = S["SportsParlayItem"];
export type SportsParlayLegItem = S["SportsParlayLegItem"];

// Admin de deportes (tarea 10).
export type UpdateSportsModalityRequest = S["UpdateSportsModalityRequest"];
export type AdminSportsMarketSetting = S["AdminSportsMarketSetting"];
export type AdminSportsMarketsResponse = S["AdminSportsMarketsResponse"];
export type UpdateSportsMarketSettingRequest = S["UpdateSportsMarketSettingRequest"];
export type AdminSportsModelVersion = S["AdminSportsModelVersion"];
export type AdminSportsReportsResponse = S["AdminSportsReportsResponse"];
export type AdminSportsCompetition = S["AdminSportsCompetition"];
export type AdminSportsHistory = S["AdminSportsHistory"];
export type AdminSportsCompetitionListResponse = S["AdminSportsCompetitionListResponse"];
export type AdminSportsMarketPerformance = S["AdminSportsMarketPerformance"];
export type AdminSportsPerformanceResponse = S["AdminSportsPerformanceResponse"];
export type AdminSportsStatusResponse = S["AdminSportsStatusResponse"];
export type AdminSportsSyncStep = S["AdminSportsSyncStep"];
/** Los filtros del desempeño, como se escriben en el formulario: vacío = sin filtro. */
export type SportsPerformanceFilters = Record<
  | "source"
  | "sport"
  | "competition_id"
  | "market_key"
  | "period"
  | "date_from"
  | "date_to"
  | "odds_min"
  | "odds_max"
  | "version",
  string
>;
export type AdminSportsRecommendationRow = S["AdminSportsRecommendationRow"];
export type AdminSportsRecommendationListResponse = S["AdminSportsRecommendationListResponse"];
