import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { PageLoader } from "./components/ui";
import { RequireAuth } from "./lib/auth";

const Landing = lazy(() => import("./pages/Landing"));
const Login = lazy(() => import("./pages/auth/Login"));
const Register = lazy(() => import("./pages/auth/Register"));
const Forgot = lazy(() => import("./pages/auth/Forgot"));
const Reset = lazy(() => import("./pages/auth/Reset"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Discover = lazy(() => import("./pages/Discover"));
const JobDetail = lazy(() => import("./pages/JobDetail"));
const Tracker = lazy(() => import("./pages/Tracker"));
const Actions = lazy(() => import("./pages/Actions"));
const Resumes = lazy(() => import("./pages/Resumes"));
const ResumeDetail = lazy(() => import("./pages/ResumeDetail"));
const Profile = lazy(() => import("./pages/Profile"));
const Preferences = lazy(() => import("./pages/Preferences"));
const Companies = lazy(() => import("./pages/Companies"));
const Automation = lazy(() => import("./pages/Automation"));
const Calendar = lazy(() => import("./pages/Calendar"));
const Emails = lazy(() => import("./pages/Emails"));
const Integrations = lazy(() => import("./pages/Integrations"));
const Analytics = lazy(() => import("./pages/Analytics"));
const SkillGaps = lazy(() => import("./pages/SkillGaps"));
const ActivityLog = lazy(() => import("./pages/ActivityLog"));
const Notifications = lazy(() => import("./pages/Notifications"));
const AccountSettings = lazy(() => import("./pages/AccountSettings"));
const Admin = lazy(() => import("./pages/admin/Admin"));

export default function App() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<Forgot />} />
        <Route path="/reset-password" element={<Reset />} />
        <Route
          path="/app"
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route index element={<Suspense fallback={<PageLoader />}><Dashboard /></Suspense>} />
          {(
            [
              ["discover", <Discover />],
              ["jobs/:id", <JobDetail />],
              ["tracker", <Tracker />],
              ["actions", <Actions />],
              ["resumes", <Resumes />],
              ["resumes/:id", <ResumeDetail />],
              ["profile", <Profile />],
              ["preferences", <Preferences />],
              ["companies", <Companies />],
              ["automation", <Automation />],
              ["calendar", <Calendar />],
              ["emails", <Emails />],
              ["integrations", <Integrations />],
              ["analytics", <Analytics />],
              ["skills", <SkillGaps />],
              ["activity", <ActivityLog />],
              ["notifications", <Notifications />],
              ["settings", <AccountSettings />],
            ] as const
          ).map(([path, el]) => (
            <Route key={path} path={path} element={<Suspense fallback={<PageLoader />}>{el}</Suspense>} />
          ))}
          <Route
            path="admin"
            element={
              <RequireAuth admin>
                <Suspense fallback={<PageLoader />}>
                  <Admin />
                </Suspense>
              </RequireAuth>
            }
          />
          <Route path="*" element={<Navigate to="/app" replace />} />
        </Route>
        {/* backend notification links without the /app prefix */}
        {["discover", "tracker", "actions", "calendar", "notifications", "resumes", "emails", "integrations"].map((p) => (
          <Route key={p} path={`/${p}`} element={<Navigate to={`/app/${p}${location.search}`} replace />} />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
