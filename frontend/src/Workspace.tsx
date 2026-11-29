import { useEffect, useRef, useState, type ReactNode, type FormEvent, type MouseEvent } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Aperture, Library, Search, Layers2, Settings2, Plus, SlidersHorizontal, LayoutGrid,
  List, ChevronLeft, ChevronRight, X, Upload, Image as ImageIcon, Download, Check,
  Loader2, AlertCircle, FolderOpen, ExternalLink, ArrowUpRight, MapPin, Network,
  LogIn, LogOut, RefreshCw, CheckCircle2, CalendarDays, FileImage, Menu } from 'lucide-react';
import { apiDownload, apiFetch, apiPost, apiUrl, PRIVATE_WORKSPACE, PUBLIC_DEMO } from './api/client';

import { ImageAssistant } from './components/ImageAssistant';
import { AuthorizedImage } from './components/AuthorizedImage';
import { SatelliteMap, type Place } from './components/SatelliteMap';
import { OrbitGuide, type GuidePage } from './components/OrbitGuide';
import { Globe2 } from 'lucide-react';
import './orbit.css';
import { SceneCoverage, type View } from './components/AreaCoverage';
import { PairComparison } from './components/PairComparison';
import { GoogleSignIn, DriveActions, AssistantStatus } from './components/GoogleWorkspace';
import { ImportQueue } from './components/ImportQueue';
import { MessageSquare } from 'lucide-react';
import './workbench.css';

type Page = GuidePage;
export type Scene = {
  coverage_view?: View;
  scene_id: string; source_id: string; title?: string; category?: string; dataset?: string;
  sensor: string; acquisition_date: string | null; preview_path: string | null;
  description: string; bounds: number[]; crs: string; resolution?: string; bands?: string;
  source_url?: string; license?: string; label_source?: string; similarity?: number;
};
type Catalog = {items: Scene[]; total: number; library_total: number; categories: Record<string, number>; datasets: Record<string, number>};
type Health = {status: string; metadata: Record<string, number>; models: Record<string, {staged: boolean}>;
  capabilities: {text_search: string; image_search: string; change_detection: string; temporal_scenes: number};
  vectors: {backend: string}};
const fmt = (value: number) => value.toLocaleString();
const sceneLabel = (scene: Scene) => scene.dataset === 'LEVIR-CD+' ? (scene.title || scene.source_id) : scene.category && scene.category !== 'Unclassified' ? scene.category : scene.title || scene.source_id;
const dateLabel = (value?: string | null) => value ? new Date(`${value.slice(0, 10)}T12:00:00`).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}) : 'Date not supplied';

function ErrorNotice({error}: {error: unknown}) {
  return error ? <div className="notice error" role="alert"><AlertCircle size={18}/><span>{error instanceof Error ? error.message : String(error)}</span></div> : null;
}
function Empty({icon = <Search size={30}/>, title, children}: {icon?: ReactNode; title: string; children: ReactNode}) {
  return <div className="empty-state"><span className="empty-icon">{icon}</span><h3>{title}</h3><p>{children}</p></div>;
}
function Busy({text = 'Loading imagery…'}: {text?: string}) {
  return <div className="loading" role="status"><Loader2 className="spin" size={21}/>{text}</div>;
}
function ApiDownloadLink({path, fallbackFilename, className, children}: {
  path: string; fallbackFilename: string; className: string; children: ReactNode;
}) {
  const [error, setError] = useState('');
  async function download(event: MouseEvent<HTMLAnchorElement>) {
    if (!PRIVATE_WORKSPACE) return;
    event.preventDefault();
    try {
      await apiDownload(path, fallbackFilename);
      setError('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }
  return <>
    <a className={className} href={PRIVATE_WORKSPACE ? '#' : apiUrl(path)} download={!PRIVATE_WORKSPACE ? '' : undefined} onClick={download}>
      {children}
    </a>
    {error && <span className="helper" role="alert">{error}</span>}
  </>;
}
function Modal({title, children, onClose, wide = false}: {title: string; children: ReactNode; onClose: () => void; wide?: boolean}) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose); closeRef.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeRef.current();
      if (e.key === 'Tab') {
        const elements = ref.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), select, textarea');
        if (!elements?.length) {e.preventDefault(); return;}
        const first = elements[0], last = elements[elements.length - 1];
        if (e.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) {e.preventDefault(); last.focus();}
        else if (!e.shiftKey && (document.activeElement === last || document.activeElement === ref.current)) {e.preventDefault(); first.focus();}
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {document.body.style.overflow = oldOverflow; document.removeEventListener('keydown', onKey); previous?.focus();};
  }, []);
  return <div className="modal-backdrop" onMouseDown={e => {if (e.target === e.currentTarget) onClose();}}>
    <div className={`modal ${wide ? 'wide' : ''}`} ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="dialog-title">
      <div className="modal-header"><h2 id="dialog-title">{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={onClose}><X size={21}/></button></div>
      {children}
    </div>
  </div>;
}
function SceneCard({scene, onSelect, list}: {scene: Scene; onSelect: (scene: Scene) => void; list?: boolean}) {
  return <button className={`scene-card ${list ? 'list-card' : ''}`} onClick={() => onSelect(scene)}>
    <div className="scene-image">{scene.preview_path ? <AuthorizedImage src={scene.preview_path} loading="lazy" alt={`${sceneLabel(scene)} satellite image`}/> : <ImageIcon size={32}/>}
      <span className="image-label">{scene.dataset || scene.sensor}</span>
    </div>
    <div className="scene-caption"><div className="scene-title"><h3>{sceneLabel(scene)}</h3><span className="scene-open"><Plus size={16}/></span></div>
      <p className="source-id">{scene.source_id}</p>
      <div className="scene-meta"><span>{scene.resolution || scene.sensor}</span><span>{scene.similarity !== undefined ? `Score ${scene.similarity.toFixed(2)}` : scene.acquisition_date ? dateLabel(scene.acquisition_date) : 'RGB image'}</span></div>
    </div>
  </button>;
}

function ImportDialog({onClose}: {onClose: () => void}) {
  return <Modal title="Import imagery" onClose={onClose}><ImportQueue/></Modal>;
}

function SceneDialog({scene, onClose, onSimilar, onAsk}: {onAsk: (s: Scene) => void; scene: Scene; onClose: () => void; onSimilar: (scene: Scene) => void}) {
  const [coverageView, setCoverageView] = useState<View>(scene.coverage_view || 'aerial');
  const detail = useQuery({queryKey: ['scene', scene.scene_id], queryFn: () => apiFetch<any>(`/api/scene/${scene.scene_id}`)});
  const metadata = detail.data?.metadata || {};
  const url = metadata.source_url || scene.source_url;
  return <Modal title={sceneLabel(scene)} onClose={onClose} wide>
    <div className="scene-detail"><div className="detail-image">{scene.preview_path && <AuthorizedImage src={scene.preview_path} alt={scene.source_id}/>}<span>Original image preview</span></div>
      <div className="detail-info"><span className="eyebrow">{scene.dataset || metadata.dataset || 'LOCAL IMAGERY'}</span><h3>{scene.source_id}</h3><p>{metadata.description || scene.description}</p>
        <dl><dt>Sensor</dt><dd>{scene.sensor}</dd><dt>Resolution</dt><dd>{scene.resolution || metadata.resolution || 'Not supplied'}</dd><dt>Acquired</dt><dd>{dateLabel(scene.acquisition_date)}</dd><dt>Coordinates</dt><dd>{scene.bounds.length === 4 ? scene.bounds.map(n => n.toFixed(4)).join(', ') : 'Not supplied'}</dd><dt>Label source</dt><dd>{metadata.label_source || scene.label_source || 'Imported metadata'}</dd></dl>
        {url && /^https?:\/\//.test(url) && <a className="text-link" href={url} target="_blank" rel="noreferrer">Dataset source <ExternalLink size={15}/></a>}
        <p className="helper">{metadata.license || scene.license || 'Use according to the source imagery terms.'}</p><ErrorNotice error={detail.error}/>
        <button className="button primary full" onClick={() => onSimilar(scene)}><Search size={17}/>Find similar images</button>
        {!PUBLIC_DEMO && <>
          <SceneCoverage id={scene.scene_id} view={coverageView} onView={setCoverageView}/>
          <button className="button full" onClick={() => onAsk({...scene, coverage_view: coverageView})}><MessageSquare size={17}/>Ask about this image</button>
          <DriveActions sceneId={scene.scene_id}/>
        </>}
        <ApiDownloadLink className="button full" path={`/api/scene/${scene.scene_id}/download`} fallbackFilename={scene.source_id}>
          <Download size={17}/>Download original
        </ApiDownloadLink>
      </div>
    </div>
  </Modal>;
}

function Changes({health}: {health?: Health}) {
  const client = useQueryClient();
  const [start, setStart] = useState(''); const [end, setEnd] = useState('');
  const queue = useQuery({queryKey: ['review'], queryFn: () => apiFetch<any[]>('/api/review-queue')});
  const analyze = useMutation({mutationFn: () => apiPost<any[]>('/api/change/analyze', {start_date: start, end_date: end}), onSuccess: () => client.invalidateQueries({queryKey: ['review']})});
  const decision = useMutation({mutationFn: ({id, label}: {id: string; label: string}) => apiPost(`/api/review/${id}/decision`, {analyst_label: label, analyst_id: localStorage.getItem('geosearch-user') || 'local analyst'}), onSuccess: () => client.invalidateQueries({queryKey: ['review']})});
  const eligible = health?.capabilities.temporal_scenes || 0;
  return <><div className="page-heading"><div><span className="eyebrow">COMPARE & REVIEW</span><h1>Change analysis</h1><p>Compare the same location over time, then review the evidence.</p></div><ApiDownloadLink className="button" path="/api/export/change-events/download" fallbackFilename="geosearch-changes.json"><Download size={17}/>Export events</ApiDownloadLink></div>
    <PairComparison/>
    <form className="analysis-form panel" onSubmit={e => {e.preventDefault(); analyze.mutate();}}><label className="field">Start date<input type="date" value={start} onChange={e => setStart(e.target.value)} required/></label><label className="field">End date<input type="date" min={start} value={end} onChange={e => setEnd(e.target.value)} required/></label><button className="button primary" disabled={analyze.isPending || eligible < 2}>{analyze.isPending ? <Loader2 className="spin" size={17}/> : <Layers2 size={17}/>}Analyze changes</button></form>
    <p className="helper">{eligible} dated, georeferenced scenes available. Only matching coverage and sensor pairs are compared. Results use the local image-difference baseline and need human review.</p>
    <ErrorNotice error={analyze.error || decision.error || queue.error}/>
    {analyze.isSuccess && <div className="notice" role="status">{analyze.data.length ? `${analyze.data.length} candidate changes found.` : 'No changes found for compatible scene pairs in this date range.'}</div>}
    <div className="section-heading"><h2>Review queue <span className="count">{queue.data?.length || 0}</span></h2><span>Pending decisions</span></div>
    {queue.isLoading ? <Busy/> : !queue.data?.length ? <Empty icon={<Layers2 size={30}/>} title="No changes waiting for review">{eligible < 2 ? 'Import dated GeoTIFFs with matching geographic coverage to get started. EuroSAT RGB contains independent images, so it is not used for temporal comparisons.' : 'Run an analysis over a date range with overlapping scenes. Detected changes will appear here.'}</Empty> : <div className="review-grid">{queue.data.map(event => <article className="review-card panel" key={event.id}><div className="review-images">{[['Before', event.before_preview], ['After', event.after_preview], ['Change mask', event.mask_preview]].map(([label, src]) => <figure key={label}>{src && <AuthorizedImage src={src} alt={label}/>}<figcaption>{label}</figcaption></figure>)}</div><h3>{event.change_type.replaceAll('-', ' ')}</h3><p>{dateLabel(event.before_date)} – {dateLabel(event.after_date)}</p><p className="helper">{event.changed_area_pct}% candidate area · Score {event.confidence.toFixed(2)}</p><div className="review-actions"><button className="button" disabled={decision.isPending} onClick={() => decision.mutate({id: event.id, label: 'reject'})}><X size={16}/>Reject</button><button className="button primary" disabled={decision.isPending} onClick={() => decision.mutate({id: event.id, label: 'confirm'})}><Check size={16}/>Confirm</button></div></article>)}</div>}
  </>;
}

function Collections({onSelect}: {onSelect: (scene: Scene) => void}) {
  const clusters = useQuery({queryKey: ['clusters'], queryFn: () => apiFetch<{groups: {id: number; count: number; samples: Scene[]}[]}>('/api/clusters')});
  return <><div className="page-heading"><div><span className="eyebrow">VISUAL EXPLORATION</span><h1>Similar scenes, together</h1><p>Explore groups based on image appearance. These are exploratory groups, not verified land-cover classes.</p></div></div>
    <ErrorNotice error={clusters.error}/>{clusters.isLoading ? <Busy text="Grouping your imagery…"/> : !clusters.data?.groups?.length ? <Empty icon={<Network size={30}/>} title="Your collections will appear here">Import imagery to explore visual groups.</Empty> : clusters.data.groups.map(group => <section className="collection" key={group.id}><div className="section-heading"><h2>Visual group {group.id + 1}</h2><span>{fmt(group.count)} images</span></div><div className="image-grid">{group.samples.map(scene => <SceneCard key={scene.scene_id} scene={scene} onSelect={onSelect}/>)}</div></section>)}
  </>;
}

function Account({onClose, onChange}: {onClose: () => void; onChange: () => void}) {
  const [register, setRegister] = useState(false); const [username, setUsername] = useState(''); const [password, setPassword] = useState('');
  const auth = useMutation({mutationFn: () => apiPost<{token: string; username: string}>(`/api/auth/${register ? 'register' : 'login'}`, {username, password}), onSuccess: data => {localStorage.setItem('geosearch-token', data.token); localStorage.setItem('geosearch-user', data.username); onChange(); onClose();}});
  if (PRIVATE_WORKSPACE) return <Modal title="Private workspace account" onClose={onClose}><p className="modal-intro">Signed in as {localStorage.getItem('geosearch-user') || 'workspace owner'}.</p><button className="button full" onClick={() => {localStorage.removeItem('geosearch-token'); localStorage.removeItem('geosearch-user'); window.location.reload();}}><LogOut size={17}/>Sign out</button></Modal>;
  return <Modal title={register ? 'Create local account' : 'Sign in'} onClose={onClose}><p className="modal-intro">An account identifies your review decisions on this computer.</p><GoogleSignIn signedIn={() => {onChange(); onClose();}}/><form onSubmit={e => {e.preventDefault(); auth.mutate();}}><label className="field">Username<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)}/></label><label className="field">Password<input type="password" autoComplete={register ? 'new-password' : 'current-password'} required minLength={register ? 8 : undefined} value={password} onChange={e => setPassword(e.target.value)}/></label><ErrorNotice error={auth.error}/><button className="button primary full" disabled={auth.isPending}>{auth.isPending ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button></form><button className="text-link account-switch" onClick={() => setRegister(!register)}>{register ? 'Already have an account? Sign in' : 'Create an account'}</button></Modal>;
}

export default function Workspace() {
  const ownerSession = useQuery({
    queryKey: ['auth-session'],
    queryFn: () => apiFetch<{user_id: string; username: string}>('/api/auth/session'),
    enabled: PRIVATE_WORKSPACE,
    retry: false,
  });
  const canAccessWorkspace = !PRIVATE_WORKSPACE || Boolean(ownerSession.data);
  const [page, setPage] = useState<Page>('library'); const [mobileNav, setMobileNav] = useState(false);
  const [chatScene, setChatScene] = useState<Scene|null>(null);
  const [mapPlace, setMapPlace] = useState<Place|null>(null);
  const [category, setCategory] = useState(''); const [dataset, setDataset] = useState('');
  const [filter, setFilter] = useState(''); const [debouncedFilter, setDebouncedFilter] = useState('');
  const [sort, setSort] = useState('name'); const [offset, setOffset] = useState(0); const [list, setList] = useState(false);
  const [chatQuestion,setChatQuestion]=useState<{text:string; id:number}|null>(null);
  const [selected, setSelected] = useState<Scene | null>(null); const [importOpen, setImportOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false); const [username, setUsername] = useState(localStorage.getItem('geosearch-user') || '');
  const [query, setQuery] = useState(''); const [searchTitle, setSearchTitle] = useState(''); const [results, setResults] = useState<Scene[] | null>(null);
  const imageInput = useRef<HTMLInputElement>(null);
  const health = useQuery({queryKey: ['health'], queryFn: () => apiFetch<Health>('/api/health'), refetchInterval: 30000, retry: 1, enabled: canAccessWorkspace});
  useEffect(() => {const timer = window.setTimeout(() => {setDebouncedFilter(filter); setOffset(0);}, 250); return () => clearTimeout(timer);}, [filter]);
  const catalog = useQuery({queryKey: ['catalog', debouncedFilter, category, dataset, sort, offset], queryFn: ({signal}) => apiFetch<Catalog>(`/api/catalog?${new URLSearchParams({q: debouncedFilter, category, dataset, sort, offset: String(offset), limit: '24'})}`, {signal}), retry: 1, enabled: canAccessWorkspace});
  const search = useMutation({mutationFn: async ({kind, value}: {kind: 'text' | 'similar' | 'image'; value: string | File}) => {
    if (kind === 'text') return (await apiPost<{results: Scene[]}>('/api/search/text/detailed', {query: value, limit: 48})).results;
    if (kind === 'similar') return apiPost<Scene[]>('/api/search/similar', {scene_id: value, limit: 24});
    const form = new FormData(); form.append('file', value);
    return apiFetch<Scene[]>('/api/search/upload', {method: 'POST', body: form});
  }, onSuccess: data => setResults(data)});
  function navigate(next: Page) {setChatQuestion(null); setPage(next); setMobileNav(false);}
  function runSearch(text: string) {setQuery(text); setSearchTitle(text); setResults(null); navigate('search'); search.mutate({kind: 'text', value: text});}
  function similar(scene: Scene) {setSelected(null); setSearchTitle(`Similar to ${scene.source_id}`); setQuery(''); setResults(null); navigate('search'); search.mutate({kind: 'similar', value: scene.scene_id});}
  const allNav = [{id: 'library', label: 'Imagery library', icon: Library}, {id: 'map', label: 'Satellite map', icon: Globe2}, {id: 'chat', label: 'Image chat', icon: MessageSquare}, {id: 'search', label: 'Search imagery', icon: Search}, {id: 'changes', label: 'Change analysis', icon: Layers2}, {id: 'collections', label: 'Visual collections', icon: Network}] as const;
  const nav = PUBLIC_DEMO ? allNav.filter(({id}) => id !== 'chat' && id !== 'changes') : allNav;
  const data = catalog.data; const total = data?.library_total || 0;
  const hasPairs = Boolean(data?.datasets['LEVIR-CD+']);
  const featured = useQuery({queryKey: ['featured-levir'], enabled: hasPairs && page === 'library' && !dataset && !filter && !category,
    staleTime: 300000, queryFn: ({signal}) => apiFetch<Catalog>('/api/catalog?dataset=LEVIR-CD%2B&limit=4', {signal})});
  const chooseCategory = (value: string) => {setCategory(value); setOffset(0); navigate('library');};
  useEffect(() => {
    if (ownerSession.data?.username) setUsername(ownerSession.data.username);
  }, [ownerSession.data?.username]);
  if (PRIVATE_WORKSPACE && !ownerSession.data) {
    return <div className="app-shell"><main className="content"><section className="panel settings-panel"><span className="eyebrow">PRIVATE WORKSPACE</span><h1>Sign in to GeoSearch</h1><p>Only the authorized Google account can access this workspace.</p><ErrorNotice error={ownerSession.error}/><GoogleSignIn signedIn={() => {void ownerSession.refetch();}}/></section></main><footer className="workspace-footer"><span>GeoSearch <span> / </span> Earth observation, closer.</span><span>Owner access only</span></footer></div>;
  }
  return <div className={`app-shell${PUBLIC_DEMO ? ' public-demo' : ''}`}>
    <aside className={`sidebar ${mobileNav ? 'mobile-open' : ''}`}>
      <a className="brand" href="#" onClick={e => {e.preventDefault(); navigate('library');}}><span className="brand-icon"><Aperture size={25} strokeWidth={1.7}/></span><span>GeoSearch<span className="brand-sub">EARTH OBSERVATION</span></span></a>
      <div className="workspace-label"><span className="workspace-monogram">G</span><div>{PRIVATE_WORKSPACE ? 'Private workspace' : PUBLIC_DEMO ? 'Public demo' : 'My workspace'}<small>{PRIVATE_WORKSPACE ? 'Owner-only access' : PUBLIC_DEMO ? 'Read-only sample' : 'Local library'}</small></div><span className="workspace-badge">{PRIVATE_WORKSPACE ? 'OWNER' : PUBLIC_DEMO ? 'DEMO' : 'LOCAL'}</span></div>
      <span className="nav-label">WORKSPACE</span><nav aria-label="Main navigation">{nav.map(({id, label, icon: Icon}) => <button key={id} className={`nav-item ${page === id ? 'active' : ''}`} onClick={() => {if(id==='chat') setChatScene(null);navigate(id);}} aria-current={page === id ? 'page' : undefined}><Icon size={18}/>{label}{id === 'library' && <span className="nav-count">{fmt(total)}</span>}</button>)}</nav>
      <div className="sidebar-datasets"><span className="nav-label">DATASETS</span><button className={`dataset-link ${!dataset && page === 'library' ? 'current' : ''}`} onClick={() => {setDataset(''); setCategory(''); setOffset(0); navigate('library');}}><FolderOpen size={17}/>All imagery<span>{fmt(total)}</span></button>{Object.entries(data?.datasets || {}).map(([name, count]) => <button className={`dataset-link ${dataset === name && page === 'library' ? 'current' : ''}`} key={name} onClick={() => {setDataset(name); setCategory(''); setOffset(0); navigate('library');}}><span className="dataset-mark"/>{name}<span>{fmt(count)}</span></button>)}</div>
      <div className="sidebar-bottom"><div className="local-status"><span className={`status-dot ${health.isError ? 'offline' : health.data ? '' : 'pending'}`}/><span>{health.isError ? 'Service unavailable' : health.data ? PRIVATE_WORKSPACE ? 'Private service connected' : PUBLIC_DEMO ? 'Demo service connected' : 'Local backend connected' : 'Connecting…'}</span></div>{!PUBLIC_DEMO && <><button className={`nav-item ${page === 'system' ? 'active' : ''}`} onClick={() => navigate('system')}><Settings2 size={18}/>Workspace settings</button><button className="account-button" onClick={() => setAccountOpen(true)}><span className="avatar">{username ? username.slice(0, 2).toUpperCase() : 'G'}</span><span>{username || 'Guest workspace'}<small>{username ? 'Signed in' : 'Sign in to identify reviews'}</small></span><LogIn size={17}/></button></>}</div>
    </aside>
    <div className="main-shell"><header className="topbar"><div className="breadcrumb"><button className="icon-button mobile-menu" onClick={() => setMobileNav(!mobileNav)} aria-label="Toggle navigation"><Menu size={21}/></button><span>Workspace</span><span className="breadcrumb-divider">/</span><strong>{page === 'system' ? 'Settings' : nav.find(n => n.id === page)?.label}</strong></div><div className="topbar-actions">{!PUBLIC_DEMO && <>{!PRIVATE_WORKSPACE && <a href={apiUrl('/api/docs')} target="_blank" rel="noreferrer" className="docs-link">API docs <ExternalLink size={14}/></a>}<button className="button primary small" onClick={() => setImportOpen(true)}><Plus size={17}/>Import imagery</button></>}</div></header>
      <main className="content" id="main-content">
        {PUBLIC_DEMO && <div className="notice" role="note">Public read-only demo. Browse sample imagery, explore the satellite map and visual collections, and search published labels. Imports, image uploads, accounts, reviews, chat, and model-backed tools are disabled.</div>}
        {health.isError && <div className="notice error" role="alert"><AlertCircle size={18}/><span>{PUBLIC_DEMO ? 'The demo service is unavailable. Try again shortly.' : 'The backend is unavailable. Start the local server, then retry.'}</span><button className="text-link" onClick={() => {health.refetch(); catalog.refetch();}}>Retry</button></div>}
        {page === 'library' && <>
          <div className="page-heading"><div><span className="eyebrow">{PUBLIC_DEMO ? 'PUBLIC SAMPLE DATASET' : 'YOUR EARTH OBSERVATION ARCHIVE'}</span><h1>Imagery library</h1><p>{PUBLIC_DEMO ? 'Browse the sample and inspect its source labels and metadata.' : 'Browse your images or open a scene to ask about it.'}</p></div><span className="archive-count"><Library size={17}/>{fmt(total)} images</span></div>
          {!category && !filter && !dataset && total > 0 && <section className="dataset-feature"><div className="feature-copy"><span className="eyebrow">{hasPairs ? 'LEVIR-CD+' : 'EUROSAT RGB'}</span><h2>{hasPairs ? 'Before and after, in detail.' : 'Land cover from Sentinel-2'}</h2><p>{hasPairs ? 'Explore paired overhead images and compare building changes against the published masks.' : 'Browse ten land-cover classes, from forest to residential areas.'}</p><div className="feature-tags"><span>{hasPairs ? '1024 × 1024 pixels' : '10 land-cover classes'}</span><span>{hasPairs ? '0.5 m imagery' : '10 m imagery'}</span></div><button className="text-link" onClick={() => {setDataset(hasPairs ? 'LEVIR-CD+' : 'EuroSAT RGB'); setOffset(0);}}>Explore the dataset <FolderOpen size={16}/></button></div><div className="feature-mosaic" aria-hidden="true">{(hasPairs ? featured.data?.items : data?.items)?.slice(0, 4).map((scene, i) => <div key={scene.scene_id} className={`mosaic-${i}`}>{scene.preview_path && <AuthorizedImage src={scene.preview_path} alt=""/>}</div>)}<span>{hasPairs ? 'LEVIR-CD+ / RGB' : 'Sentinel-2 / RGB'}</span></div></section>}
          <div className="library-toolbar"><div className="filter-input"><Search size={18}/><input aria-label="Filter library" value={filter} onChange={e => setFilter(e.target.value)} placeholder="Filter by name or description…"/>{filter && <button className="icon-button" onClick={() => setFilter('')} aria-label="Clear library filter"><X size={16}/></button>}</div><div className="toolbar-right"><label className="select-label"><SlidersHorizontal size={16}/><select aria-label="Sort imagery" value={sort} onChange={e => {setSort(e.target.value); setOffset(0);}}><option value="name">Name A–Z</option><option value="newest">Newest first</option><option value="oldest">Oldest first</option></select></label><div className="view-switch" aria-label="Display mode"><button aria-label="Grid view" aria-pressed={!list} className={!list ? 'selected' : ''} onClick={() => setList(false)}><LayoutGrid size={18}/></button><button aria-label="List view" aria-pressed={list} className={list ? 'selected' : ''} onClick={() => setList(true)}><List size={18}/></button></div></div></div>
          <div className="category-tabs" aria-label="Land-cover category"><button className={!category ? 'selected' : ''} onClick={() => chooseCategory('')}>All imagery <span>{fmt(total)}</span></button>{Object.entries(data?.categories || {}).map(([name, count]) => <button key={name} className={category === name ? 'selected' : ''} onClick={() => chooseCategory(name)}>{name}<span>{fmt(count)}</span></button>)}</div>
          <div className="results-heading"><h2>{category || dataset || 'All imagery'}<span className="count">{fmt(data?.total || 0)}</span></h2><span>Click an image to inspect</span></div>
          <ErrorNotice error={catalog.error}/>{catalog.isLoading ? <Busy/> : !data?.items.length ? <Empty icon={<Library size={30}/>} title={total ? 'No imagery matches these filters' : PUBLIC_DEMO ? 'Sample imagery is not available yet' : 'Start your imagery library'}>{total ? <button className="button" onClick={() => {setFilter(''); setCategory(''); setDataset(''); setOffset(0);}}>Clear filters</button> : PUBLIC_DEMO ? 'Please try again after the sample dataset has finished staging.' : <button className="button primary" onClick={() => setImportOpen(true)}>Import imagery</button>}</Empty> : <div className={list ? 'image-list' : 'image-grid'}>{data.items.map(scene => <SceneCard scene={scene} key={scene.scene_id} list={list} onSelect={setSelected}/>)}</div>}
          {!!data?.total && <footer className="pagination"><span>Showing {offset + 1}–{Math.min(offset + 24, data.total)} of {fmt(data.total)} images</span><div><button className="button small" aria-label="Previous page" disabled={offset === 0 || catalog.isFetching} onClick={() => setOffset(Math.max(0, offset - 24))}><ChevronLeft size={17}/>Previous</button><button className="button small" aria-label="Next page" disabled={offset + 24 >= data.total || catalog.isFetching} onClick={() => setOffset(offset + 24)}>Next<ChevronRight size={17}/></button></div></footer>}
          {dataset === 'EuroSAT RGB' && <p className="archive-note">EuroSAT RGB images are independent 64 × 64 pixel samples. The RGB release omits dates and coordinates.</p>}
          {dataset === 'LEVIR-CD+' && <button className="text-link" onClick={() => navigate('changes')}>Open before-and-after comparison <ArrowUpRight size={16}/></button>}
        </>}
        {page === 'search' && <><div className="page-heading"><div><span className="eyebrow">FIND YOUR NEXT PERSPECTIVE</span><h1>Search imagery</h1><p>{PUBLIC_DEMO ? 'Search descriptions and reference labels.' : 'Search descriptions and reference labels, or use an image to find similar scenes.'}</p></div><span className="method-tag">{health.data?.capabilities.text_search === 'hybrid' ? 'Hybrid search' : 'Metadata search'}</span></div><form className="search-form" onSubmit={e => {e.preventDefault(); if (query.trim()) runSearch(query);}}><Search size={23}/><input aria-label="Search imagery query" value={query} onChange={e => setQuery(e.target.value)} placeholder="Try “forest”, “industrial buildings” or “river”…"/>{!PUBLIC_DEMO && <button type="button" className="image-search-button" onClick={() => imageInput.current?.click()} aria-label="Search using an image" disabled={search.isPending}><ImageIcon size={21}/></button>}<button className="button primary" disabled={!query.trim() || search.isPending}>Search</button><input ref={imageInput} type="file" hidden accept=".png,.jpg,.jpeg,.webp,.tif,.tiff" onChange={e => {const file = e.target.files?.[0]; if (file) {setSearchTitle(`Similar to ${file.name}`); setResults(null); search.mutate({kind: 'image', value: file});} e.target.value = '';}}/></form><div className="search-suggestions"><span>Try a landscape</span>{['Forest', 'River', 'Residential', 'Industrial buildings', 'Agricultural fields'].map(value => <button key={value} disabled={search.isPending} onClick={() => runSearch(value)}>{value}</button>)}</div><p className="helper">{health.data?.capabilities.text_search === 'hybrid' ? 'Ranking combines image embeddings with searchable metadata.' : 'Text results come from supplied labels and descriptions. Image similarity uses a statistical baseline until a compatible neural encoder is installed.'} Ranking scores are not probabilities.</p><ErrorNotice error={search.error}/>{search.isPending ? <Busy text="Searching your library…"/> : results === null ? <Empty icon={<Search size={30}/>} title="A new way into your archive">Start with a landscape, a land-cover class, or a reference image.</Empty> : <><div className="section-heading"><h2>{searchTitle}<span className="count">{results.length}</span></h2></div>{results.length ? <div className="image-grid">{results.map(scene => <SceneCard key={scene.scene_id} scene={scene} onSelect={setSelected}/>)}</div> : <Empty title="No matching imagery">Try a broader description, or add more imagery to the library.</Empty>}</>}</>}
        {page === 'map' && <SatelliteMap initial={mapPlace}/>}
        {page === 'chat' && <ImageAssistant initialQuestion={chatQuestion} initial={chatScene} inspect={setSelected} openMap={p=>{setMapPlace(p);navigate('map');}} key={chatScene?.scene_id||'library'}/>}
        {page === 'changes' && <Changes health={health.data}/>}
        {page === 'collections' && <Collections onSelect={setSelected}/>}
        {page === 'system' && <><div className="page-heading"><div><span className="eyebrow">WORKSPACE</span><h1>Settings & system</h1><p>See what is running and how this workspace processes your imagery.</p></div><button className="button" onClick={() => health.refetch()}><RefreshCw size={17}/>Refresh status</button></div><div className="settings-grid"><section className="panel settings-panel"><AssistantStatus/></section><section className="panel settings-panel"><h2>Library search</h2><dl><dt>Backend</dt><dd>{health.data ? 'Connected' : 'Unavailable'}</dd><dt>Library</dt><dd>{fmt(total)} images</dd><dt>Text search</dt><dd>{health.data?.capabilities.text_search === 'hybrid' ? 'Hybrid retrieval' : 'Metadata & labels'}</dd><dt>Image search</dt><dd>{health.data?.capabilities.image_search?.includes('fallback') ? 'Statistical baseline' : health.data?.capabilities.image_search || 'Unknown'}</dd><dt>Change analysis</dt><dd>Pixel difference and modelled area coverage</dd></dl><p className="helper">Neural models are optional. Unstaged models are not used or downloaded during searches.</p></section><section className="panel settings-panel"><h2>Legacy model folders</h2>{Object.entries(health.data?.models || {}).map(([name, status]) => <div className="model-row" key={name}><span>{name}</span><span className={`model-status ${status.staged ? 'staged' : ''}`}>{status.staged ? 'Files staged' : 'Not installed'}</span></div>)}<p className="helper">Staged files do not guarantee a compatible, loaded encoder. The processing status reports the active method.</p></section><section className="panel settings-panel"><h2>Dataset provenance</h2><p>EuroSAT RGB · Helber, Bischke, Dengel & Borth</p><p>Balanced sample: 100 images per class, selected with a fixed seed. The complete official archive is retained locally.</p><a className="text-link" href="https://zenodo.org/records/7711810" target="_blank" rel="noreferrer">View original dataset <ExternalLink size={15}/></a></section><section className="panel settings-panel"><DriveActions/></section><section className="panel settings-panel"><h2>Your account</h2><p>{username ? `Signed in as ${username}` : 'You are using a guest workspace.'}</p><button className="button" onClick={() => {if (username) {localStorage.removeItem('geosearch-token'); localStorage.removeItem('geosearch-user'); window.location.reload();} else setAccountOpen(true);}}>{username ? <LogOut size={17}/> : <LogIn size={17}/>} {username ? 'Sign out' : 'Sign in'}</button></section></div></>}
      </main><footer className="workspace-footer"><span>GeoSearch <span> / </span> Earth observation, closer.</span><span>{PRIVATE_WORKSPACE ? 'Private owner workspace' : PUBLIC_DEMO ? 'Public read-only demo' : 'Local workspace'}</span></footer>
      {!PUBLIC_DEMO&&!selected&&!importOpen&&!accountOpen&&!mobileNav&&<OrbitGuide page={page} ask={text=>{setChatScene(null);navigate("chat");setChatQuestion({text,id:Date.now()});}} go={p=>{if(p==='chat')setChatScene(null);navigate(p);}}/>}
    </div>
    {!PUBLIC_DEMO && importOpen && <ImportDialog onClose={() => setImportOpen(false)}/>}{selected && <SceneDialog scene={selected} onClose={() => setSelected(null)} onSimilar={similar} onAsk={s=>{setSelected(null);setChatScene(s);navigate('chat');}}/>}{!PUBLIC_DEMO && accountOpen && <Account onClose={() => setAccountOpen(false)} onChange={() => setUsername(localStorage.getItem('geosearch-user') || '')}/>}
  </div>;
}
