// These tests save screenshots into docs/, which is published with the code. Refuse to run on
// anything but the demo data, so a real company's numbers can't end up there.
const DEMO_FILES = /^(syndicated_market\.csv|pos_store_weekly\.csv|shipments\.xlsx|panel_brand\.csv|panel_switching\.csv|(\d{8}-\d{6}_)?lakeshore_on_resend_.*\.csv)$/;
const DEMO_BRANDS = ["Hearthstone", "Maple Hearth", "Pantry Select", "Prairie Oven", "Sunfield"];

export default async function demoDataOnly() {
  const get = async (p: string) => {
    const r = await fetch(`http://127.0.0.1:8000/api/${p}`);
    if (!r.ok) throw new Error(`Couldn't confirm the app is on demo data: /api/${p} answered ${r.status}.`);
    return r.json();
  };
  const files: string[] = (await get("hub/sources")).loads.map((l: { file: string }) => l.file);
  const brands: string[] = (await get("filters")).brands;
  const other = [...files.filter((f) => !DEMO_FILES.test(f)), ...brands.filter((b) => !DEMO_BRANDS.includes(b))];
  if (other.length) throw new Error(`The app isn't on demo data only (found ${other.join(", ")}). These tests publish screenshots, so they won't run.`);
}
