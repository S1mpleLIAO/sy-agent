frappe.ui.form.on('SY Purchase Category', {
  setup(frm) {
    frm.set_query('default_purchaser', () => ({
      query: 'senyuan.services.assignment.search_buyers',
    }));
  },
});
