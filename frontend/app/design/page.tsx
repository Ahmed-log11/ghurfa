import DesignFlow from '@/components/design/DesignFlow';
import { RequireSignIn } from '@/components/nav/session';

export const metadata = { title: 'Ghurfa · Design your room' };

export default function DesignPage() {
  return <RequireSignIn><DesignFlow /></RequireSignIn>;
}
