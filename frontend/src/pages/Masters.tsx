import { useEffect, useState } from "react";
import { api } from "../api";
import type { Masters as MastersT } from "../api";
import { Heading, Panel, Spinner } from "../ui";

const Empty = () => <div className="empty">No records yet. Customers, exporters and products appear here once a shipment is approved.</div>;
const dash = (v: unknown) => (v == null || v === "" ? "—" : String(v));

export default function Masters() {
  const [m, setM] = useState<MastersT | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.masters().then(setM).catch((e) => setErr(e.message)); }, []);
  return (
    <>
      <div className="page-head"><div><h1>Masters</h1><p>Customers, exporters and products taken from approved shipments only.</p></div></div>
      {err && <div className="error">{err}</div>}
      {!m ? !err && <div className="empty"><Spinner dark /></div> : (
        <div className="grid">
          <Panel>
            <Heading title={`Customers (${m.customers.length})`} />
            {m.customers.length === 0 ? <Empty /> : (
              <table className="t"><thead><tr><th>Name</th><th>Address</th><th>Country</th><th>Port of discharge</th><th>Incoterm</th><th>Currency</th><th className="num">Shipments</th><th>Last shipment</th></tr></thead>
                <tbody>{m.customers.map((c) => <tr key={c.name}><td>{c.name}</td><td>{dash(c.address)}</td><td>{dash(c.country)}</td><td>{dash(c.port_discharge)}</td><td>{dash(c.incoterm)}</td><td>{dash(c.currency)}</td><td className="num">{dash(c.shipments)}</td><td className="mono">{dash(c.last_reference)}</td></tr>)}</tbody></table>
            )}
          </Panel>
          <Panel>
            <Heading title={`Exporters (${m.exporters.length})`} />
            {m.exporters.length === 0 ? <Empty /> : (
              <table className="t"><thead><tr><th>Name</th><th>Address</th><th>IEC</th><th>GSTIN</th><th>Country</th><th className="num">Shipments</th><th>Last shipment</th></tr></thead>
                <tbody>{m.exporters.map((c) => <tr key={c.name}><td>{c.name}</td><td>{dash(c.address)}</td><td className="mono">{dash(c.iec)}</td><td className="mono">{dash(c.gstin)}</td><td>{dash(c.country)}</td><td className="num">{c.shipments}</td><td className="mono">{dash(c.last_reference)}</td></tr>)}</tbody></table>
            )}
          </Panel>
          <Panel>
            <Heading title={`Products (${m.products.length})`} />
            {m.products.length === 0 ? <Empty /> : (
              <table className="t"><thead><tr><th>Description</th><th>HS code</th><th>Unit</th><th className="num">Last price</th><th>Currency</th><th>Last shipment</th></tr></thead>
                <tbody>{m.products.map((c) => <tr key={c.description + (c.hs_code ?? "")}><td>{c.description}</td><td className="mono">{dash(c.hs_code)}</td><td>{dash(c.unit)}</td><td className="num">{dash(c.last_price)}</td><td>{dash(c.currency)}</td><td className="mono">{dash(c.last_reference)}</td></tr>)}</tbody></table>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
