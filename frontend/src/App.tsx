import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Workspace from './Workspace';
import { SpeakerProvider } from './components/Speaker';

const queryClient = new QueryClient({defaultOptions: {queries: {refetchOnWindowFocus: false, staleTime: 30000, retry: 1}}});
export default function App() {
  return <QueryClientProvider client={queryClient}><SpeakerProvider><Workspace/></SpeakerProvider></QueryClientProvider>;
}
