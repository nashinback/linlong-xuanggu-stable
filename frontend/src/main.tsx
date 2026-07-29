import ReactDOM from "react-dom/client";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  // 开发环境不使用 StrictMode：与 lightweight-charts 等「直接操作 DOM」库叠加时，易出现 effect 双跑后图表一闪即空白
  <App />,
);
