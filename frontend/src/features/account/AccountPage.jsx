import PageHeader from "@/components/ui/PageHeader.jsx";
import PasswordCard from "./PasswordCard.jsx";
import SessionsCard from "./SessionsCard.jsx";
import TwoFactorCard from "./TwoFactorCard.jsx";

export default function AccountPage() {
  return (
    <>
      <PageHeader trail={["Security & Governance", "My account"]} title="My account" />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <PasswordCard />
        <TwoFactorCard />
        <div className="lg:col-span-2">
          <SessionsCard />
        </div>
      </div>
    </>
  );
}
