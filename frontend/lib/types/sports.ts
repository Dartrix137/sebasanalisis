import type { components } from "../api/schema";

type S = components["schemas"];

export type SportsEventItem = S["SportsEventItem"];
export type SportsEventListResponse = S["SportsEventListResponse"];
export type SportsEvaluationItem = S["SportsEvaluationItem"];
export type SportsAnalysisResponse = S["SportsAnalysisResponse"];
export type SportsDailyRecommendation = S["SportsDailyRecommendation"];
export type SportsDailyResponse = S["SportsDailyResponse"];
export type SportsEvaluateRequest = S["SportsEvaluateRequest"];
export type SportsEvaluationResponse = S["SportsEvaluationResponse"];

// Gestion de capital y registro de apuestas (tarea 9). El capital entra y sale
// con el mismo modelo; FastAPI lo publica dos veces (-Input/-Output).
export type SportsBankrollSettings = S["SportsBankrollSettings-Output"];
export type SportsBankrollUpdate = S["SportsBankrollSettings-Input"];
export type SportsBankrollState = S["SportsBankrollState"];
export type SportsBankrollResponse = S["SportsBankrollResponse"];
export type SportsBetCreate = S["SportsBetCreate"];
export type SportsBetCorrection = S["SportsBetCorrection"];
export type SportsBetItem = S["SportsBetItem"];
export type SportsBetListResponse = S["SportsBetListResponse"];
export type SportsBetTotals = S["SportsBetTotals"];
export type SportsMarketTotals = S["SportsMarketTotals"];
export type SportsStatsResponse = S["SportsStatsResponse"];
