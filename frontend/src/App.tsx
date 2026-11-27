import { useAuth } from "./auth";
import Login from "./views/Login";
import ShareholderView from "./views/ShareholderView";
import ProxyView from "./views/ProxyView";
import SecretaryView from "./views/SecretaryView";
import AuditorView from "./views/AuditorView";

const ROLE_LABEL: Record<string, string> = {
  shareholder: "股东端",
  proxy: "代理端",
  secretary: "秘书台",
  auditor: "计票复核端",
};

export default function App() {
  const { person, logout } = useAuth();
  if (!person) return <Login />;

  return (
    <div className="layout">
      <div className="topbar">
        <div>
          <h1>股东会议案表决（虚构演示）</h1>
          <div className="sub">
            登记日名册固定 · 按份额防双花 · 预签凭据/在线核验双路 · 截止封存后仅复核 ·
            章程互斥修订联署（全份支持一份、双口径受理）
          </div>
        </div>
        <div className="identity">
          <div style={{ textAlign: "right" }}>
            <strong>
              {person.name}（{person.code}）
            </strong>
            <div className="sub">{ROLE_LABEL[person.role]}</div>
          </div>
          <button className="ghost" onClick={logout}>
            退出
          </button>
        </div>
      </div>
      {person.role === "shareholder" && <ShareholderView />}
      {person.role === "proxy" && <ProxyView />}
      {person.role === "secretary" && <SecretaryView />}
      {person.role === "auditor" && <AuditorView />}
    </div>
  );
}
