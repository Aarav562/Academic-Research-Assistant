"""note graph and approaches

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('explorations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('notes', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('approaches', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'complete', 'failed')", name='explorations_status_check'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_explorations_owner_id'), 'explorations', ['owner_id'], unique=False)
    op.create_index('uq_explorations_one_pending', 'explorations', ['owner_id'], unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_table('note_comparisons',
    sa.Column('first_id', sa.UUID(), nullable=False),
    sa.Column('second_id', sa.UUID(), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=False),
    sa.Column('text_key', sa.String(length=64), nullable=False),
    sa.CheckConstraint('first_id < second_id', name='note_comparisons_order_check'),
    sa.ForeignKeyConstraint(['first_id', 'owner_id'], ['notes.id', 'notes.owner_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['second_id', 'owner_id'], ['notes.id', 'notes.owner_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('first_id', 'second_id')
    )
    op.create_index(op.f('ix_note_comparisons_owner_id'), 'note_comparisons', ['owner_id'], unique=False)
    op.create_index(op.f('ix_note_comparisons_second_id'), 'note_comparisons', ['second_id'], unique=False)
    op.add_column('citations', sa.Column('exploration_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_citations_exploration_id'), 'citations', ['exploration_id'], unique=False)
    op.create_foreign_key('citations_exploration_id_fkey', 'citations', 'explorations', ['exploration_id'], ['id'], ondelete='CASCADE')
    op.drop_constraint('citations_one_parent_check', 'citations', type_='check')
    op.create_check_constraint('citations_one_parent_check', 'citations', 'num_nonnulls(message_id, note_id, exploration_id) = 1')
    op.alter_column('note_links', 'confidence', new_column_name='similarity')
    op.add_column('notes', sa.Column('embedding', postgresql.ARRAY(sa.REAL()), nullable=True))
    op.add_column('notes', sa.Column('embedding_key', sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column('notes', 'embedding_key')
    op.drop_column('notes', 'embedding')
    op.alter_column('note_links', 'similarity', new_column_name='confidence')
    op.execute('DELETE FROM citations WHERE exploration_id IS NOT NULL')
    op.drop_constraint('citations_one_parent_check', 'citations', type_='check')
    op.create_check_constraint('citations_one_parent_check', 'citations', 'num_nonnulls(message_id, note_id) = 1')
    op.drop_constraint('citations_exploration_id_fkey', 'citations', type_='foreignkey')
    op.drop_index(op.f('ix_citations_exploration_id'), table_name='citations')
    op.drop_column('citations', 'exploration_id')
    op.drop_index(op.f('ix_note_comparisons_second_id'), table_name='note_comparisons')
    op.drop_index(op.f('ix_note_comparisons_owner_id'), table_name='note_comparisons')
    op.drop_table('note_comparisons')
    op.drop_index('uq_explorations_one_pending', table_name='explorations', postgresql_where=sa.text("status = 'pending'"))
    op.drop_index(op.f('ix_explorations_owner_id'), table_name='explorations')
    op.drop_table('explorations')
