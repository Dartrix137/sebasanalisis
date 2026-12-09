"""sports_model_versions: version 1 de los modelos, con su tramo A

Fase 6, tarea 5, paso 6. Solo datos.

Guarda la version 1 de cada mercado del futbol y del baloncesto medido en el
tramo A del criterio alterno (PLATAFORMA_COMPLETA.md 8.5): sus parametros y
sus informes tal cual salieron, corridos una sola vez el 2026-12-09. Pasar el
tramo A no valida el mercado: cada informe dice `tramo_a_passed` y
`market_verdict` "sin medir" hasta el tramo B.

Un mercado tiene una sola fila por version (`uq_sports_model_version`): los
informes de cada tramo y de cada lado van juntos en `report_json.reports`.

No pisa nada: si ya hay una version 1 de un mercado, no la toca. El downgrade
borra solo las filas que dejo esta migracion (version 1 con estos mismos
parametros).

Revision ID: b5d7e2c8a419
Revises: a9c4e6f1b237
Create Date: 2026-12-09
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b5d7e2c8a419"
down_revision: str | None = "a9c4e6f1b237"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VERSIONS = json.loads(
    r"""
{
 "basketball.handicap": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_points",
    "window_days": 730,
    "xi": 0.004
   },
   "by_period": {
    "full": {
     "min_games": 10,
     "model": "points_normal",
     "ridge": 5.0,
     "window_days": 730,
     "xi": 0.004
    }
   },
   "criterion": "tramo_a",
   "data": "api-sports (plan gratis): NBA 2022-23 a 2024-25, sin pretemporada ni exhibicion; opcion (a), por partido",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6912180965279356,
     "ci": {
      "high": -0.05529758824572597,
      "low": -0.09001663350389372
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "f65215ad518588a2e3faec7c4afa8d503f094cbac9acbe6b9250cf991f72a832",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.07349570636216798,
     "market_key": "basketball.handicap",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6177223901657676,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:13:08",
     "tramo_a_passed": true
    }
   ]
  }
 },
 "basketball.points": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_points",
    "window_days": 730,
    "xi": 0.004
   },
   "by_period": {
    "first_half": {
     "min_games": 10,
     "model": "points_normal",
     "ridge": 5.0,
     "window_days": 730,
     "xi": 0.004
    },
    "full": {
     "min_games": 10,
     "model": "points_normal",
     "ridge": 5.0,
     "window_days": 730,
     "xi": 0.004
    }
   },
   "criterion": "tramo_a",
   "data": "api-sports (plan gratis): NBA 2022-23 a 2024-25, sin pretemporada ni exhibicion; opcion (a), por partido",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6932769816668224,
     "ci": {
      "high": -0.02629848601746751,
      "low": -0.059528195978081094
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "2cdf4b258347cb5600b644cb5ce307f3a12f5f3fe24a83d8e72bcf6983d21f43",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.04322826954660467,
     "market_key": "basketball.points",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6500487121202178,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:13:02",
     "tramo_a_passed": true
    },
    {
     "baseline_log_loss": 0.6904529725950709,
     "ci": {
      "high": -0.013285748138629634,
      "low": -0.04169658482010772
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "b19e1d81048398bd50f1e4b0412de9e4f90fa66a36aa781802e9378e20f28075",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.027414616205977963,
     "market_key": "basketball.points",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6630383563890929,
     "period": "first_half",
     "reasons": [],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:13:04",
     "tramo_a_passed": true
    }
   ]
  }
 },
 "basketball.team_points": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_points",
    "window_days": 730,
    "xi": 0.004
   },
   "by_period": {
    "full": {
     "min_games": 10,
     "model": "points_normal",
     "ridge": 5.0,
     "window_days": 730,
     "xi": 0.004
    }
   },
   "by_side": true,
   "criterion": "tramo_a",
   "data": "api-sports (plan gratis): NBA 2022-23 a 2024-25, sin pretemporada ni exhibicion; opcion (a), por partido",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6905426744830702,
     "ci": {
      "high": -0.031939018456318864,
      "low": -0.06482460246683482
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "0abd412ca37715fb5e8b9e70dd0ead7e3a815b34e252e56f5a8357dec748f05e",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.048628304185422994,
     "market_key": "basketball.team_points",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6419143702976472,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": "home",
     "tested_at": "2026-12-09T12:13:05",
     "tramo_a_passed": true
    },
    {
     "baseline_log_loss": 0.6916039130506816,
     "ci": {
      "high": -0.028359154990087742,
      "low": -0.0627150277330363
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "2688470c08320ba5fd71a393ae5affb5e9cc3d63fc71c5e928d674e89abf3196",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.04578726039841003,
     "market_key": "basketball.team_points",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6458166526522716,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": "away",
     "tested_at": "2026-12-09T12:13:06",
     "tramo_a_passed": true
    }
   ]
  }
 },
 "basketball.winner": {
  "params": {
   "baseline": {
    "model": "home_win_rate_laplace"
   },
   "by_period": {
    "full": {
     "home_advantage": 50.0,
     "initial": 1500.0,
     "k": 20.0,
     "min_games": 10,
     "model": "elo"
    }
   },
   "criterion": "tramo_a",
   "data": "api-sports (plan gratis): NBA 2022-23 a 2024-25, sin pretemporada ni exhibicion; opcion (a), por partido",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6898901619447343,
     "ci": {
      "high": -0.050681594078139255,
      "low": -0.09382384839100458
     },
     "confidence": 0.9958333333333333,
     "criterion": "tramo_a",
     "data_fingerprint": "a85ecf1d4324f923146270491ada8fd6e5fb2aa433ad5a4d2bda2c935a59da5e",
     "events": 2626,
     "k": 12,
     "log_loss_diff": -0.07249882476366865,
     "market_key": "basketball.winner",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6173913371810656,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:13:01",
     "tramo_a_passed": true
    }
   ]
  }
 },
 "football.corners": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_count",
    "window_days": 730,
    "xi": 0.002
   },
   "by_period": {
    "full": {
     "k_ref": 10.0,
     "min_matches": 6,
     "model": "count_negbin",
     "referee_rounds": 3,
     "ridge": 0.001,
     "window_days": 730,
     "xi": 0.002
    }
   },
   "criterion": "tramo_a",
   "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26 (arbitro solo en E0)",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "not_measured": {
    "first_half": "football-data no trae el dato del primer tiempo"
   },
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6806775646182313,
     "ci": {
      "high": 0.011737090044125948,
      "low": -0.00811361303464221
     },
     "confidence": 0.9916666666666667,
     "criterion": "tramo_a",
     "data_fingerprint": "401cb50e6bba334f55ea54a8526a4e46666949e0d8809d3b139cab5f8bc5e192",
     "events": 3401,
     "k": 6,
     "log_loss_diff": 0.0018744456025274199,
     "market_key": "football.corners",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6825520102207587,
     "period": "full",
     "reasons": [
      "el intervalo de la diferencia de log-loss [-0.00811, 0.01174] al 99.17% no queda bajo 0"
     ],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:12:57",
     "tramo_a_passed": false
    }
   ]
  }
 },
 "football.fouls": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_count",
    "window_days": 730,
    "xi": 0.002
   },
   "by_period": {
    "full": {
     "k_ref": 10.0,
     "min_matches": 6,
     "model": "count_negbin",
     "referee_rounds": 3,
     "ridge": 0.001,
     "window_days": 730,
     "xi": 0.002
    }
   },
   "criterion": "tramo_a",
   "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26 (arbitro solo en E0)",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "not_measured": {
    "first_half": "football-data no trae el dato del primer tiempo"
   },
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6844207551953918,
     "ci": {
      "high": -0.0198552972187955,
      "low": -0.05375267265359611
     },
     "confidence": 0.9916666666666667,
     "criterion": "tramo_a",
     "data_fingerprint": "b0cee1bde7d4df5c0b7461a7accc5d74e14e24e15d56ff3b9bdcb0a9a4fe06d5",
     "events": 3401,
     "k": 6,
     "log_loss_diff": -0.036931658928042954,
     "market_key": "football.fouls",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6474890962673487,
     "period": "full",
     "reasons": [],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:12:58",
     "tramo_a_passed": true
    }
   ]
  }
 },
 "football.goals": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_count",
    "window_days": 730,
    "xi": 0.002
   },
   "by_period": {
    "first_half": {
     "max_goals": 10,
     "min_matches": 6,
     "model": "dixon_coles",
     "ridge": 0.001,
     "window_days": 1095,
     "xi": 0.002
    },
    "full": {
     "max_goals": 10,
     "min_matches": 6,
     "model": "dixon_coles",
     "ridge": 0.001,
     "window_days": 1095,
     "xi": 0.002
    }
   },
   "criterion": "tramo_a",
   "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26 (arbitro solo en E0)",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6685125558308024,
     "ci": {
      "high": 0.00807585533367641,
      "low": -0.012634455639379899
     },
     "confidence": 0.9916666666666667,
     "criterion": "tramo_a",
     "data_fingerprint": "92512a4eb32e9dc72a1b0ac7d271007007706b1e1418c20412db8b8948084767",
     "events": 3431,
     "k": 6,
     "log_loss_diff": -0.0022329255088467943,
     "market_key": "football.goals",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6662796303219556,
     "period": "full",
     "reasons": [
      "el intervalo de la diferencia de log-loss [-0.01263, 0.00808] al 99.17% no queda bajo 0"
     ],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:12:54",
     "tramo_a_passed": false
    },
    {
     "baseline_log_loss": 0.639802116277906,
     "ci": {
      "high": 0.014786436073379936,
      "low": -0.003869918639267443
     },
     "confidence": 0.9916666666666667,
     "criterion": "tramo_a",
     "data_fingerprint": "a5c56aa624b1a5f11567be0555cf782e335890d1c30e550aac7ab6aeabdbf18d",
     "events": 3430,
     "k": 6,
     "log_loss_diff": 0.005310233496503955,
     "market_key": "football.goals",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6451123497744099,
     "period": "first_half",
     "reasons": [
      "el intervalo de la diferencia de log-loss [-0.00387, 0.01479] al 99.17% no queda bajo 0"
     ],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:12:56",
     "tramo_a_passed": false
    }
   ]
  }
 },
 "football.yellow_cards": {
  "params": {
   "baseline": {
    "min_rows": 30,
    "model": "league_average_count",
    "window_days": 730,
    "xi": 0.002
   },
   "by_period": {
    "full": {
     "k_ref": 10.0,
     "min_matches": 6,
     "model": "count_negbin",
     "referee_rounds": 3,
     "ridge": 0.001,
     "window_days": 730,
     "xi": 0.002
    }
   },
   "criterion": "tramo_a",
   "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26 (arbitro solo en E0)",
   "line_rule": "floor(mediana del historial de la liga en la ventana) + 0,5; en el handicap, la de la diferencia con el signo para el local",
   "min_history": 100,
   "not_measured": {
    "first_half": "football-data no trae el dato del primer tiempo"
   },
   "refit_days": 7,
   "test_seasons": "las dos ultimas de cada liga"
  },
  "report": {
   "reports": [
    {
     "baseline_log_loss": 0.6475134084338003,
     "ci": {
      "high": 0.007215236959625488,
      "low": -0.01693362267998471
     },
     "confidence": 0.9916666666666667,
     "criterion": "tramo_a",
     "data_fingerprint": "10be0d6df181fd04a88c70946af1948ce64b7f68ed2997823bca2ad6ce878117",
     "events": 3401,
     "k": 6,
     "log_loss_diff": -0.004482815998395375,
     "market_key": "football.yellow_cards",
     "market_verdict": "sin medir",
     "min_events": 1000,
     "model_log_loss": 0.6430305924354051,
     "period": "full",
     "reasons": [
      "el intervalo de la diferencia de log-loss [-0.01693, 0.00722] al 99.17% no queda bajo 0"
     ],
     "seed": 0,
     "side": null,
     "tested_at": "2026-12-09T12:13:00",
     "tramo_a_passed": false
    }
   ]
  }
 }
}
"""
)


def upgrade() -> None:
    bind = op.get_bind()
    for key, row in sorted(VERSIONS.items()):
        bind.execute(
            sa.text(
                "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), 1, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 1)"
            ),
            {"k": key, "p": json.dumps(row["params"]), "r": json.dumps(row["report"])},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key, row in sorted(VERSIONS.items()):
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 1 AND params_json = CAST(:p AS jsonb)"
            ),
            {"k": key, "p": json.dumps(row["params"])},
        )
