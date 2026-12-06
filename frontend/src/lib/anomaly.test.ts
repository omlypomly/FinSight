import { describe, expect, it } from "vitest";
import { contributionBars, describeFeatures, rarityLabel, reasonText, scoreBarWidth, signed } from "./anomaly";

const feat = (name: string, value: number) => ({ name, value, description: "" });

describe("describeFeatures", () => {
  it("undoes the log transforms", () => {
    const [amount, ratio, gap] = describeFeatures([
      feat("log_amount", Math.log1p(249.99)),
      feat("amount_vs_category", Math.log(12)),
      feat("log_minutes_since_prev", Math.log1p(4)),
    ]);
    expect(amount.value).toBe("$249.99");
    expect(ratio).toMatchObject({ value: "12× usual", unusual: true });
    expect(gap).toMatchObject({ value: "4 min", unusual: true });
  });

  it("formats flags, counts and travel speed", () => {
    const [isNew, burst, travel, none] = describeFeatures([
      feat("merchant_is_new", 1),
      feat("txns_last_1h", 1),
      feat("country_switch_speed", 1 / 3),
      feat("country_switch_speed", 0),
    ]);
    expect(isNew).toMatchObject({ value: "Yes", unusual: true });
    expect(burst).toMatchObject({ value: "1 purchase", unusual: false });
    expect(travel).toMatchObject({ value: "2.0 h earlier", unusual: true });
    expect(none).toMatchObject({ value: "No", unusual: false });
  });

  it("shows unknown features raw instead of failing", () => {
    expect(describeFeatures([feat("mystery", 0.12345)])[0].value).toBe("0.123");
  });
});

describe("score helpers", () => {
  it("describes percentiles", () => {
    expect(rarityLabel(100)).toBe("Higher than every training purchase");
    expect(rarityLabel(99.6)).toBe("Top 0.4% of training purchases");
    expect(rarityLabel(42.7)).toBe("Higher than 42% of training purchases");
  });

  it("clamps the bar width", () => {
    expect(scoreBarWidth(0.1)).toBe(0);
    expect(scoreBarWidth(0.9)).toBe(100);
    expect(scoreBarWidth(0.575)).toBeCloseTo(50);
  });
});

describe("explanations", () => {
  it("words a reason in plain language", () => {
    expect(reasonText("txns_last_1h", 6)).toEqual({ label: "Purchases, last hour", value: "6 purchases" });
    expect(reasonText("mystery", 0.5)).toEqual({ label: "mystery", value: "0.500" });
  });

  it("keeps the largest pushes and folds the rest so the total is unchanged", () => {
    const c = [
      { name: "txns_last_1h", value: 6, typical: 0, contribution: 0.2 },
      { name: "merchant_is_new", value: 1, typical: 0, contribution: 0.05 },
      { name: "hour_rarity", value: 3, typical: 1, contribution: -0.1 },
      { name: "is_round_amount", value: 0, typical: 0, contribution: 0.01 },
    ];
    const { bars, rest } = contributionBars(c, 3);
    expect(bars.map((b) => b.name)).toEqual(["txns_last_1h", "hour_rarity", "merchant_is_new"]);
    expect(bars[0]).toMatchObject({ width: 100, direction: "up", value: "6 purchases", typical: "0 purchases" });
    expect(bars[1]).toMatchObject({ width: 50, direction: "down" });
    expect(rest).toBeCloseTo(0.01);
    const total = bars.reduce((s, b) => s + b.contribution, 0) + rest;
    expect(total).toBeCloseTo(0.16);
  });

  it("formats signed changes", () => {
    expect(signed(0.1421)).toBe("+0.142");
    expect(signed(-0.01)).toBe("\u22120.010");
  });
});
