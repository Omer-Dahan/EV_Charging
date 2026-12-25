// Routes are not wired up yet; see README.md for the contract.
export default {
  fetch(): Response {
    return Response.json({ error: "not_found" }, { status: 404 });
  },
} satisfies ExportedHandler;
