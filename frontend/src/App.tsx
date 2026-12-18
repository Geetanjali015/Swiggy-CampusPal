import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthDrawer, useAuthDrawerSync } from "@/components/AuthDrawer";
import LandingPage from "@/pages/landing/LandingPage";
import { useAuth } from "@/store/auth";
import Layout from "@/components/Layout";
import { Empty, Toaster } from "@/components/ui";
import { ForgotPasswordPage, LoginPage, ResetPasswordPage, SignupPage } from "@/pages/AuthPages";
import HomePage from "@/pages/HomePage";
import DiscoverPage from "@/pages/DiscoverPage";
import RestaurantPage from "@/pages/RestaurantPage";
import { CreateSquadPage, JoinPage, SquadsPage } from "@/pages/SquadsPages";
import SquadLayout, { useSquad } from "@/pages/squad/SquadLayout";
import SquadOverview, { SquadInvitePage } from "@/pages/squad/SquadOverview";
import SquadCartPage from "@/pages/squad/SquadCart";
import { SharedListPage, SharedRoomPage } from "@/pages/squad/SharedRooms";
import { SquadBillPage, SquadCheckoutPage, SquadPaymentsPage } from "@/pages/squad/SquadMoney";
import SquadChatPage from "@/pages/squad/SquadChat";
import { CartPage, OrderPage, OrdersPage } from "@/pages/OrderPages";
import { NotificationsPage, ProfilePage, SwiggySettingsPage } from "@/pages/AccountPages";
import AdminPage from "@/pages/admin/AdminPage";

function RequireAuth({ children, admin = false }: { children: ReactNode; admin?: boolean }) {
  const token = useAuth((s) => s.token);
  const user = useAuth((s) => s.user);
  const loc = useLocation();
  if (!token) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (admin && !user?.isAdmin) return <Empty title="Admins only">You need an admin account to open this page.</Empty>;
  return <>{children}</>;
}

function SquadTracking() {
  const { squad } = useSquad();
  if (!squad.order) return <Empty title="No order yet" />;
  return <OrderPage idOverride={squad.order.id} />;
}

// Signed-out visitors at / see the public homepage; everyone else gets the app shell.
function AppShell() {
  const token = useAuth((s) => s.token);
  const { pathname } = useLocation();
  if (!token && pathname === "/") return <LandingPage />;
  return <Layout />;
}

function NotFound() {
  return <Empty title="Page not found">That page doesn't exist. <a className="font-semibold text-brand" href="/">Go home</a></Empty>;
}

export default function App() {
  const { background, location } = useAuthDrawerSync();
  return (
    <>
      <div inert={background ? true : undefined}>
      <Routes location={background ?? location}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/welcome" element={<LandingPage />} />
        <Route element={<AppShell />}>
          <Route path="/join/:token" element={<JoinPage />} />
          <Route path="/" element={<RequireAuth><HomePage /></RequireAuth>} />
          <Route path="/discover" element={<RequireAuth><DiscoverPage /></RequireAuth>} />
          <Route path="/restaurants/:source/:id" element={<RequireAuth><RestaurantPage /></RequireAuth>} />
          <Route path="/squads" element={<RequireAuth><SquadsPage /></RequireAuth>} />
          <Route path="/squads/new" element={<RequireAuth><CreateSquadPage /></RequireAuth>} />
          <Route path="/join" element={<RequireAuth><JoinPage /></RequireAuth>} />
          <Route path="/squads/:id" element={<RequireAuth><SquadLayout /></RequireAuth>}>
            <Route index element={<SquadOverview />} />
            <Route path="cart" element={<SquadCartPage />} />
            <Route path="shared" element={<SharedListPage />} />
            <Route path="shared/:roomId" element={<SharedRoomPage />} />
            <Route path="bill" element={<SquadBillPage />} />
            <Route path="checkout" element={<SquadCheckoutPage />} />
            <Route path="tracking" element={<SquadTracking />} />
            <Route path="payments" element={<SquadPaymentsPage />} />
            <Route path="settlement" element={<Navigate to="../payments" relative="path" replace />} />
            <Route path="chat" element={<SquadChatPage />} />
            <Route path="invite" element={<SquadInvitePage />} />
          </Route>
          <Route path="/cart" element={<RequireAuth><CartPage /></RequireAuth>} />
          <Route path="/orders" element={<RequireAuth><OrdersPage /></RequireAuth>} />
          <Route path="/orders/:orderId" element={<RequireAuth><OrderPage /></RequireAuth>} />
          <Route path="/notifications" element={<RequireAuth><NotificationsPage /></RequireAuth>} />
          <Route path="/profile" element={<RequireAuth><ProfilePage /></RequireAuth>} />
          <Route path="/settings/swiggy" element={<RequireAuth><SwiggySettingsPage /></RequireAuth>} />
          <Route path="/admin" element={<RequireAuth admin><AdminPage /></RequireAuth>} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
      </div>
      {background && (
        <AuthDrawer>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/signup" element={<SignupPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          </Routes>
        </AuthDrawer>
      )}
      <Toaster />
    </>
  );
}
