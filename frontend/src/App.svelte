<script>
  import Router from "svelte-spa-router";
  import { onMount } from "svelte";
  import { loadAdminMode } from "./lib/admin.js";
  onMount(loadAdminMode);
  import { wrap } from "svelte-spa-router/wrap";
  import Layout from "./components/Layout.svelte";
  import InventoryPage from "./pages/InventoryPage.svelte";
  import OverviewPage from "./pages/OverviewPage.svelte";
  import SettingsPage from "./pages/SettingsPage.svelte";
  import GroupsPage from "./pages/GroupsPage.svelte";
  import Toast from "./components/Toast.svelte";

  const routes = {
    "/": OverviewPage,
    "/settings": SettingsPage,
    "/groups": GroupsPage,
    "/reconciliation": wrap({ asyncComponent: () => import("./pages/ReconciliationPage.svelte") }),
    "/network-discovery": wrap({ asyncComponent: () => import("./pages/NetworkDiscoveryPage.svelte") }),
    "/inventory": InventoryPage,
    "/inventory/:type": InventoryPage,
    "/inventory/:type/:id": InventoryPage,
    "/map": wrap({ asyncComponent: () => import("./pages/MapPage.svelte") }),
    "/map/:root": wrap({ asyncComponent: () => import("./pages/MapPage.svelte") }),
    "/docs": wrap({ asyncComponent: () => import("./pages/DocsPage.svelte") }),
    "/docs/:id": wrap({ asyncComponent: () => import("./pages/DocsPage.svelte") }),
  };
</script>

<Layout>
  <Router {routes} />
</Layout>
<Toast />

<style>
  :global(body) {
    margin: 0;
    min-height: 100vh;
  }
  :global(#app) {
    min-height: 100vh;
  }
</style>
