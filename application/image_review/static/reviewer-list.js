import { jsonAttribute } from '../../static/js/util/jsonAttribute.js';

function checkEmpty(str1, str2) {
    $('#editReviewerSubmitButton')[0].disabled = !(str1.length > 0 && str2.length > 0);
}

$(document).ready(() => {
    setTimeout(() => {
        $('#flash-messages-container').fadeOut(200);
    }, 5000);

    for (const reviewer of reviewers) {
        const url = `https://darc.soest.hawaii.edu/review/${reviewer.name.replace(/ /g, '-')}`
        $('#reviewerTable').find('tbody').append(`
        <tr>
            <td><a href="${url}" class="aquaLink" style="font-weight: 500;">${reviewer.name}</a></td>
            <td>${reviewer.phylum}</td>
            <td>${reviewer.focus}</td>
            <td>${reviewer.organization}</td>
            <td><a href="mailto:${reviewer.email}?subject=${url}" class="aquaLink">${reviewer.email}</a></td>
            <td class="text-center">
                <button 
                    type="button" 
                    data-bs-toggle="modal" 
                    data-reviewer='${jsonAttribute(reviewer)}' 
                    data-bs-target="#editReviewerModal" 
                    class="editButton">
                        Edit
                </button>
            </td>
        </tr>
        `);
    }

    $('#editReviewerModal').on('show.bs.modal', function (e) {
        const reviewer = $(e.relatedTarget).data('reviewer');
        const nameField = $(this).find('#editReviewerName');
        const phylumField = $(this).find('#editPhylum');

        nameField.val(reviewer.name);
        phylumField.val(reviewer.phylum);
        $(this).find('#ogReviewerName').val(reviewer.name);
        $(this).find('#editFocus').val(reviewer.focus);
        $(this).find('#editOrganization').val(reviewer.organization);
        $(this).find('#editEmail').val(reviewer.email);
        $(this).find('#lastContacted').val(reviewer.last_contacted);

        $('#deleteReviewerName').html(reviewer.name);
        $('#deleteReviewerButton').on('click', async () => {
            const res = await fetch(`/image-review/external-review/reviewer/${reviewer.name}`,{ method: 'DELETE' });
            if (res.ok) {
                window.location.reload();
            }
        });

        nameField.on('input', () => checkEmpty(phylumField.val(), nameField.val()));
        phylumField.on('input', () => checkEmpty(phylumField.val(), nameField.val()));
        checkEmpty(phylumField.val(), nameField.val());
    });

});
