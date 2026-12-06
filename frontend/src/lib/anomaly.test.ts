import { describe, expect, it } from "vitest";
import { describeFeatures, rarityLabel, scoreBarWidth } from "./anomaly";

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
