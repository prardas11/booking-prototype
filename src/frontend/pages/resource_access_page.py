"""Student special-resource requests and Staff/Manager review."""

import streamlit as st

from frontend.ui import Ui
from frontend.viewmodels.auth_view_model import AuthViewModel
from frontend.viewmodels.booking_view_model import BookingViewModel
from frontend.viewmodels.resource_access_view_model import ResourceAccessViewModel
from models.user import User


class ResourceAccessPage:
    @staticmethod
    def render(api, user: User) -> None:
        access = AuthViewModel.access_for(user)
        if access.can_request_special_resource_access:
            ResourceAccessPage._render_student_requests(api, user)
        elif access.can_review_special_resource_access:
            ResourceAccessPage._render_staff_review(api, user)
        else:
            Ui.page_header(
                "Special resource access",
                "Your account cannot request or review special-resource access.",
                icon=":material/lock:",
            )
            st.error("You do not have permission to access this page.", icon=":material/block:")

    @staticmethod
    def _render_student_requests(api, user: User) -> None:
        Ui.page_header(
            "Special resource access",
            "Review your requests and request access to unavailable labs.",
            icon=":material/lock_open:",
        )
        Ui.show_flash()
        booking_view = BookingViewModel(api)
        request_view = ResourceAccessViewModel(api)
        options = booking_view.restricted_resource_access_options(user)
        requests = request_view.my_requests(user)
        pending_departments = {
            request.department_id for request in requests if request.status == "Pending"
        }

        if options:
            st.markdown("### Unavailable resources")
            for option in options:
                with st.container(border=True):
                    details, action = st.columns([3, 1], vertical_alignment="center")
                    details.markdown(f"**{option.department_name}** · Unavailable")
                    details.caption(", ".join(option.resource_names))
                    if option.department_id in pending_departments:
                        action.button(
                            "Request pending",
                            key=f"access_request_pending_{option.department_id}",
                            disabled=True,
                            width="stretch",
                        )
                    elif action.button(
                        "Request access",
                        key=f"access_request_{option.department_id}",
                        icon=":material/lock_open:",
                        width="stretch",
                    ):
                        try:
                            request_view.request_access(user, option.department_id)
                        except Exception as error:  # noqa: BLE001 - shown to the user
                            Ui.show_error(error)
                        else:
                            Ui.flash(
                                f"Access request submitted for {option.department_name}.",
                                "success",
                            )
                            st.rerun()
        else:
            st.info(
                "You currently have access to all special-resource departments.",
                icon=":material/check_circle:",
            )

        st.markdown("### Your requests")
        if not requests:
            st.caption("You have not submitted any access requests.")
            return
        for request in requests:
            with st.container(border=True):
                label = f"**{request.department_name}** · {request.status}"
                st.markdown(label)
                st.caption(
                    f"Requested {request.requested_at}"
                    + (
                        f" · Reviewed by {request.reviewer_name} on {request.reviewed_at}"
                        if request.reviewer_name and request.reviewed_at
                        else ""
                    )
                )

    @staticmethod
    def _render_staff_review(api, user: User) -> None:
        Ui.page_header(
            "Access requests",
            "Review student requests for special-resource departments.",
            icon=":material/approval:",
            eyebrow="Staff and Learning Resources Manager",
        )
        Ui.show_flash()
        requests = ResourceAccessViewModel(api).pending_requests(user)
        if not requests:
            st.info("There are no pending special-resource access requests.", icon=":material/inbox:")
            return

        for request in requests:
            with st.container(border=True):
                st.markdown(f"**{request.department_name}**")
                st.caption(
                    f"{request.requester_name} · {request.requester_institutional_id} · "
                    f"{request.requester_department} · Requested {request.requested_at}"
                )
                approve, deny = st.columns(2)
                if approve.button(
                    "Approve",
                    key=f"approve_access_request_{request.request_id}",
                    type="primary",
                    icon=":material/check:",
                ):
                    ResourceAccessPage._review(api, user, request.request_id, approve=True)
                if deny.button(
                    "Deny",
                    key=f"deny_access_request_{request.request_id}",
                    icon=":material/block:",
                ):
                    ResourceAccessPage._review(api, user, request.request_id, approve=False)

    @staticmethod
    def _review(api, user: User, request_id: int, *, approve: bool) -> None:
        try:
            ResourceAccessViewModel(api).review_request(user, request_id, approve=approve)
        except Exception as error:  # noqa: BLE001 - shown to the user
            Ui.show_error(error)
        else:
            Ui.flash(
                "Access request approved." if approve else "Access request denied.",
                "success" if approve else "info",
            )
            st.rerun()
