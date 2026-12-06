// plotly.js-dist-min ships without type definitions. FinSight only calls
// react() and purge(), so a minimal declaration is enough (no @types package).
declare module "plotly.js-dist-min" {
  type Data = Record<string, unknown>;
  type Layout = Record<string, unknown>;
  type Config = Record<string, unknown>;
  const Plotly: {
    react(el: HTMLElement, data: Data[], layout?: Layout, config?: Config): Promise<unknown>;
    purge(el: HTMLElement): void;
  };
  export default Plotly;
}
