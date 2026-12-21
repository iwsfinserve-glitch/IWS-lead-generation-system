import Navbar from '../components/layout/Navbar';
import TeamWeekOverview from '../components/team/TeamWeekOverview';

/**
 * My Team (IWS meeting, 10 Dec 2026): each person's next 7 days, overdue work and neglected clients.
 * Click a person for their calendar, tasks and clients (TeamMemberPage). Managers see the people who
 * report to them; Back Office and admin see every executive.
 */
export default function MyTeamPage() {
  return (
    <>
      <Navbar title="My Team" />
      <div className="page-container">
        <TeamWeekOverview />
      </div>
    </>
  );
}
