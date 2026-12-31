import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Agenda from "./pages/Agenda";
import Services, { canAdminister } from "./pages/Services";
import Profile from "./pages/Profile";
import Infos, { OldPublish } from "./pages/Infos";
import Annuaire from "./pages/Annuaire";
import ArbreFams from "./pages/ArbreFams";
import Drive from "./pages/Drive";
import DriveDoc from "./pages/DriveDoc";
import Moyennes from "./pages/Moyennes";
import { Absences, Notes } from "./pages/Scolarite";
import Cvis from "./pages/Cvis";
import Machines from "./pages/Machines";
import Boquettes, { BoquettePage } from "./pages/Boquettes";
import Surveys, { SurveyPage } from "./pages/Surveys";
import Votes, { VoteRoom } from "./pages/Votes";
import Photos, { PhotoAlbum } from "./pages/Photos";
import PhotosMe from "./pages/PhotosMe";
import PhotosManage, { PhotosManageAlbum } from "./pages/PhotosManage";
import Recharger, { RechargeReturn } from "./pages/Recharger";
import Kfet, { KfetGeneralStats, KfetHistory, KfetPgView } from "./pages/Kfet";
import { Confidentialite, MentionsLegales, TermsGate } from "./pages/Legal";

// Site de caisse : gros et réservé à quelques PG, chargé seulement quand on l'ouvre.
// Administration des rôles, réservée à quelques PG. Adresse /gestion : /admin* part vers Django (Caddy, Vite).
const Administration = lazy(() => import("./pages/Administration"));
const Caisse = lazy(() => import("./caisse/Shell"));
// Écriture d'un sondage (Com int, Zidents, admins).
const SurveyForm = lazy(() => import("./pages/SurveyForm"));
// Côté organisateurs des votes (permission « votes »).
const VotesManage = lazy(() => import("./pages/VotesManage"));
const VoteDoor = lazy(() => import("./pages/VoteDoor"));

export default function App() {
  const { me, loading } = useAuth();
  if (loading) return <div className="splash">Kinapp</div>;
  // Les pages légales se lisent aussi sans être connecté ou avant d'accepter les règles.
  if (!me || !me.terms_accepted) {
    return (
      <Routes>
        <Route path="confidentialite" element={<Confidentialite />} />
        <Route path="mentions-legales" element={<MentionsLegales />} />
        <Route path="*" element={me ? <TermsGate /> : <Login />} />
      </Routes>
    );
  }
  return (
    <Routes>
      {me.can_caisse && <Route path="caisse/*" element={<Suspense fallback={<div className="splash">K'fet</div>}><Caisse /></Suspense>} />}
      {me.admin_perms.includes("votes") && (
        <Route path="votes/:id/entree" element={<Suspense fallback={<div className="splash">Votes</div>}><VoteDoor /></Suspense>} />
      )}
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="infos" element={<Infos />} />
        <Route path="agenda" element={<Agenda />} />
        <Route path="services" element={<Services />} />
        <Route path="annuaire" element={<Annuaire />} />
        <Route path="arbre" element={<ArbreFams />} />
        <Route path="kfet" element={<Kfet />} />
        <Route path="kfet/pg/:id" element={<KfetPgView />} />
        <Route path="kfet/historique" element={<KfetHistory />} />
        <Route path="kfet/pg/:id/historique" element={<KfetHistory />} />
        <Route path="kfet/stats" element={<KfetGeneralStats />} />
        <Route path="recharger" element={<Recharger />} />
        <Route path="recharger/retour/:id" element={<RechargeReturn kind="retour" />} />
        <Route path="recharger/annule/:id" element={<RechargeReturn kind="annule" />} />
        <Route path="recharger/erreur/:id" element={<RechargeReturn kind="erreur" />} />
        <Route path="photos" element={<Photos />} />
        <Route path="photos/dossier/:fid" element={<Photos />} />
        <Route path="photos/gestion" element={<PhotosManage />} />
        <Route path="photos/gestion/:id" element={<PhotosManageAlbum />} />
        <Route path="photos/moi" element={<PhotosMe />} />
        <Route path="photos/:id" element={<PhotoAlbum />} />
        <Route path="drive" element={<Drive />} />
        <Route path="drive/doc" element={<DriveDoc />} />
        <Route path="notes" element={<Notes />} />
        <Route path="moyennes" element={<Moyennes />} />
        <Route path="absences" element={<Absences />} />
        <Route path="cvis" element={<Cvis />} />
        <Route path="machines" element={<Machines />} />
        <Route path="boquettes" element={<Boquettes />} />
        <Route path="boquettes/:key" element={<BoquettePage />} />
        <Route path="sondages" element={<Surveys />} />
        <Route path="sondages/nouveau" element={<Suspense fallback={<p className="muted">Chargement…</p>}><SurveyForm /></Suspense>} />
        <Route path="sondages/:id" element={<SurveyPage />} />
        <Route path="sondages/:id/modifier" element={<Suspense fallback={<p className="muted">Chargement…</p>}><SurveyForm /></Suspense>} />
        <Route path="votes" element={<Votes />} />
        <Route path="votes/:id" element={<VoteRoom />} />
        {me.admin_perms.includes("votes") && (
          <Route path="votes/:id/gestion" element={<Suspense fallback={<p className="muted">Chargement…</p>}><VotesManage /></Suspense>} />
        )}
        <Route path="profil" element={<Profile />} />
        <Route path="confidentialite" element={<Confidentialite />} />
        <Route path="mentions-legales" element={<MentionsLegales />} />
        <Route path="publier" element={<OldPublish />} />
        {canAdminister(me) && (
          <Route path="gestion" element={<Suspense fallback={<p className="muted">Chargement…</p>}><Administration /></Suspense>} />
        )}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
