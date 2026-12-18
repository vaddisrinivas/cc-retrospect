# Vendored assets

| Asset | Version | Licence | Source | SHA-256 |
|---|---|---|---|---|
| `echarts.min.js` | Apache ECharts 6.1.0 | Apache-2.0 | npm `echarts@6.1.0`, `dist/echarts.min.js` | `b66b25aeb4df84e33199dc21694014d336d222cbd9deb0e5a7c14bd6aa0d0fd0` |

Verify: `shasum -a 256 cc_retrospect/report/assets/echarts.min.js`

Apache-2.0 licence text: https://www.apache.org/licenses/LICENSE-2.0 (ECharts NOTICE: "Apache ECharts, Copyright 2017-2025 The Apache Software Foundation").

## Icons
Own hand-drawn 24px stroke SVG paths in the Lucide visual style (`P` object in `report.js`).
No third-party icon code is inlined. No fonts, CDN scripts or images are loaded: the report is one offline file.
