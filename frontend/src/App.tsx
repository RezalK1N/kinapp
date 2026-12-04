import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Agenda from "./pages/Agenda";
import Services from "./pages/Services";
import Profile from "./pages/Profile";
import Publish from "./pages/Publish";
import Annuaire from "./pages/Annuaire";
import Cvis from "./pages/Cvis";
import Machines from "./pages/Machines";
import Kfet, { KfetGeneralStats, KfetPgView } from "./pages/Kfet";

export default function App() {
  const { me, loading } = useAuth();
  if (loading) return <div className="splash">Kinapp</div>;
  if (!me) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="agenda" element={<Agenda />} />
        <Route path="services" element={<Services />} />
        <Route path="annuaire" element={<Annuaire />} />
        <Route path="kfet" element={<Kfet />} />
        <Route path="kfet/pg/:id" element={<KfetPgView />} />
        <Route path="kfet/stats" element={<KfetGeneralStats />} />
        <Route path="cvis" element={<Cvis />} />
        <Route path="machines" element={<Machines />} />
        <Route path="profil" element={<Profile />} />
        {me.can_publish && <Route path="publier" element={<Publish />} />}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
